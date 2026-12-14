"""Fused RMSNorm + SwiGLU forward in one Triton kernel.

Inputs:
    x:      [B, S, D] torch.bfloat16 (D must be even)
    weight: [D] torch.bfloat16
Output:
    [B, S, D // 2] torch.bfloat16

The RMS reduction is performed in FP32 and divides by the true D, never by the
padded BLOCK_SIZE. The normalized activations are kept in FP32 through the
SiLU(a) * b computation, and only the final result is cast to BF16.
"""

from __future__ import annotations

import argparse

import torch
import torch.nn.functional as F
import triton
import triton.language as tl


@triton.jit
def _fused_rmsnorm_swiglu_kernel(
    X,
    W,
    Y,
    n_rows: tl.constexpr,
    D: tl.constexpr,
    HALF_D: tl.constexpr,
    EPS: tl.constexpr,
    BLOCK_SIZE: tl.constexpr,
):
    row = tl.program_id(axis=0)
    if row >= n_rows:
        return

    offs = tl.arange(0, BLOCK_SIZE)
    mask = offs < D

    x = tl.load(X + row * D + offs, mask=mask, other=0.0).to(tl.float32)
    sq_sum = tl.sum(tl.where(mask, x * x, 0.0), axis=0)
    inv_rms = tl.rsqrt(sq_sum / D + EPS)

    half_offs = offs
    half_mask = half_offs < HALF_D

    a_logits = tl.load(
        X + row * D + half_offs, mask=half_mask, other=0.0
    ).to(tl.float32)
    wa = tl.load(W + half_offs, mask=half_mask, other=0.0).to(tl.float32)
    a = a_logits * inv_rms * wa

    b_offs = half_offs + HALF_D
    b_logits = tl.load(
        X + row * D + b_offs, mask=half_mask, other=0.0
    ).to(tl.float32)
    wb = tl.load(W + b_offs, mask=half_mask, other=0.0).to(tl.float32)
    b = b_logits * inv_rms * wb

    out = a * tl.sigmoid(a) * b
    tl.store(Y + row * HALF_D + half_offs, out, mask=half_mask)


def fused_rmsnorm_swiglu(
    x: torch.Tensor, weight: torch.Tensor, eps: float = 1e-6
) -> torch.Tensor:
    """Launch one Triton kernel for fused RMSNorm + SwiGLU forward."""
    if x.ndim != 3:
        raise ValueError(f"x must have shape [B, S, D], got {tuple(x.shape)}")
    batch, seq, d = x.shape
    if d <= 0 or d % 2 != 0:
        raise ValueError(f"D must be positive and even, got {d}")
    if tuple(weight.shape) != (d,):
        raise ValueError(
            f"weight must have shape [{d}], got {tuple(weight.shape)}"
        )
    if x.device != weight.device:
        raise ValueError("x and weight must be on the same device")
    if x.dtype != torch.bfloat16 or weight.dtype != torch.bfloat16:
        raise TypeError("x and weight must be torch.bfloat16")
    if not x.is_cuda:
        raise RuntimeError("fused_rmsnorm_swiglu requires CUDA tensors")

    x_contig = x.contiguous()
    w_contig = weight.contiguous()
    half_d = d // 2
    y = torch.empty(
        (batch, seq, half_d), dtype=torch.bfloat16, device=x.device
    )
    n_rows = batch * seq
    if n_rows == 0:
        return y

    block_size = triton.next_power_of_2(d)
    grid = (n_rows,)
    _fused_rmsnorm_swiglu_kernel[grid](
        x_contig,
        w_contig,
        y,
        n_rows=n_rows,
        D=d,
        HALF_D=half_d,
        EPS=float(eps),
        BLOCK_SIZE=block_size,
        num_warps=8 if block_size >= 8192 else 4,
        num_stages=3,
    )
    return y


@torch.no_grad()
def reference_fp32(
    x: torch.Tensor, weight: torch.Tensor, eps: float = 1e-6
) -> torch.Tensor:
    """PyTorch FP32 reference using the true hidden dimension."""
    xf = x.to(torch.float32)
    wf = weight.to(torch.float32)
    inv_rms = torch.rsqrt(xf.pow(2).mean(dim=-1, keepdim=True) + eps)
    norm = xf * inv_rms * wf
    half = norm.shape[-1] // 2
    a = norm[..., :half]
    b = norm[..., half:]
    return F.silu(a) * b


def validate_accuracy() -> None:
    """Compare the kernel with the FP32 reference for the required sizes."""
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for the Triton accuracy check")

    torch.manual_seed(0)
    for d in (3584, 5120, 8192):
        x = torch.randn((2, 64, d), device="cuda", dtype=torch.bfloat16)
        weight = torch.randn((d,), device="cuda", dtype=torch.bfloat16)
        actual = fused_rmsnorm_swiglu(x, weight)
        expected = reference_fp32(x, weight)
        max_abs_err = (
            actual.to(torch.float32) - expected
        ).abs().max().item()
        print(f"D={d} max_abs_err={max_abs_err:.6e}")
        if max_abs_err >= 1e-2:
            raise AssertionError(
                f"D={d}: max_abs_err={max_abs_err} is not below 1e-2"
            )


def benchmark(
    batch: int = 4,
    seq: int = 512,
    d: int = 3584,
    warmup: int = 10,
    rep: int = 50,
) -> float:
    """Measure effective bandwidth with Triton benchmark and CUDA Events."""
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for the bandwidth benchmark")

    x = torch.randn((batch, seq, d), device="cuda", dtype=torch.bfloat16)
    weight = torch.randn((d,), device="cuda", dtype=torch.bfloat16)

    def run() -> torch.Tensor:
        return fused_rmsnorm_swiglu(x, weight)

    ms_triton = triton.testing.do_bench(run, warmup=warmup, rep=rep)

    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    torch.cuda.synchronize()
    start.record()
    for _ in range(rep):
        run()
    end.record()
    torch.cuda.synchronize()
    ms_events = start.elapsed_time(end) / rep

    bytes_moved = (
        x.numel() * x.element_size()
        + weight.numel() * weight.element_size()
        + batch * seq * (d // 2) * 2
    )
    gbps_triton = bytes_moved / (ms_triton * 1.0e-3) / 1.0e9
    gbps_events = bytes_moved / (ms_events * 1.0e-3) / 1.0e9

    print(f"shape=({batch}, {seq}, {d})")
    print(
        f"triton.testing.do_bench: {ms_triton:.4f} ms, "
        f"{gbps_triton:.2f} GB/s"
    )
    print(
        f"CUDA Events average:      {ms_events:.4f} ms, "
        f"{gbps_events:.2f} GB/s"
    )
    return gbps_events


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fused RMSNorm + SwiGLU Triton validation and benchmark"
    )
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--B", type=int, default=4)
    parser.add_argument("--S", type=int, default=512)
    parser.add_argument("--D", type=int, default=3584)
    args = parser.parse_args()
    if not args.validate and not args.bench:
        args.validate = True
        args.bench = True
    if args.validate:
        validate_accuracy()
    if args.bench:
        benchmark(args.B, args.S, args.D)


if __name__ == "__main__":
    main()
