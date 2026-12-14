"""Forward-only fused BF16 RMSNorm + SwiGLU. Run this file on a CUDA GPU."""

import argparse
import math

import torch
import triton
import triton.language as tl
import triton.testing


@triton.jit
def _rmsnorm_swiglu(X, W, Y, D: tl.constexpr, H: tl.constexpr,
                  BLOCK: tl.constexpr, EPS: tl.constexpr):
    row = tl.program_id(0).to(tl.int64)
    i = tl.arange(0, BLOCK)
    valid = i < H
    a = tl.load(X + row * D + i, valid, other=0).to(tl.float32)
    b = tl.load(X + row * D + H + i, valid, other=0).to(tl.float32)
    sum_sq = tl.sum(a * a + b * b, axis=0)
    inv_rms = tl.rsqrt(sum_sq / D + EPS)
    wa = tl.load(W + i, valid, other=0).to(tl.float32)
    wb = tl.load(W + H + i, valid, other=0).to(tl.float32)
    a = (a * inv_rms) * wa
    b = (b * inv_rms) * wb
    gate = a / (1.0 + tl.exp(-a))
    tl.store(Y + row * H + i, (gate * b).to(tl.bfloat16), valid)


def fused_rmsnorm_swiglu(x, weight, eps=1e-6):
    """Return a contiguous BF16 [B,S,D/2] tensor; no backward is registered.

    x and weight must be contiguous and on the same CUDA device. An empty
    batch or sequence returns an empty result without launching a kernel.
    """
    if x.ndim != 3 or weight.ndim != 1:
        raise ValueError('expected x[B,S,D] and weight[D]')
    b, s, d = x.shape
    if d <= 0 or d % 2 or weight.numel() != d:
        raise ValueError('D must be positive and even, with weight.numel() == D')
    if x.dtype != torch.bfloat16 or weight.dtype != torch.bfloat16:
        raise TypeError('x and weight must be BF16')
    if not x.is_cuda or weight.device != x.device:
        raise ValueError('x and weight must share a CUDA device')
    if not x.is_contiguous() or not weight.is_contiguous():
        raise ValueError('x and weight must be contiguous')
    eps = float(eps)
    if not (torch.finfo(torch.float32).tiny <= eps <= torch.finfo(torch.float32).max):
        raise ValueError('eps must be positive and within the normal FP32 range')
    h = d // 2
    block = triton.next_power_of_2(h)
    if block > 65536:
        raise ValueError('this row kernel supports next_power_of_2(D/2) <= 65536')
    y = torch.empty((b, s, h), dtype=x.dtype, device=x.device)
    if b * s:
        with torch.cuda.device(x.device):
            _rmsnorm_swiglu[(b * s,)](
                x, weight, y, d, h, block, eps,
                num_warps=4 if block <= 2048 else 8,
                enable_fp_fusion=False,
            )
    return y


def _reference_fp32(x, weight, eps):
    xf = x.float()
    z = (xf * torch.rsqrt(xf.square().mean(dim=-1, keepdim=True) + eps)) * weight.float()
    a, b = z.chunk(2, dim=-1)
    return torch.nn.functional.silu(a) * b


def _event_ms(fn, repeats):
    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    start.record()
    for _ in range(repeats):
        fn()
    end.record()
    end.synchronize()
    return start.elapsed_time(end) / repeats


@torch.no_grad()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=int, default=4)
    parser.add_argument('--seq', type=int, default=512)
    parser.add_argument('--event-repeats', type=int, default=200)
    args = parser.parse_args()
    if min(args.batch, args.seq, args.event_repeats) < 1:
        parser.error('batch, seq and event-repeats must be positive')
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise SystemExit('A CUDA GPU with BF16 support is required')
    torch.manual_seed(2025)
    eps = 1e-6
    for d in (3584, 5120, 8192):
        # Bound the test amplitudes so BF16 output rounding itself can meet
        # 1e-2 against the *unrounded* FP32 reference. Do not clip the output.
        x = torch.empty((args.batch, args.seq, d), device='cuda').uniform_(-1, 1).bfloat16()
        w = torch.empty((d,), device='cuda').uniform_(0.5, 1).bfloat16()
        y = fused_rmsnorm_swiglu(x, w, eps)
        ref = _reference_fp32(x, w, eps)
        err = (y.float() - ref).abs().max().item()
        if not math.isfinite(err) or not err < 1e-2:
            raise AssertionError(f'D={d}: max_abs_err={err:.8g} (expected < 1e-2)')

        # Time the actual kernel only, with a preallocated output. Count weight
        # bytes once (unique logical bytes); this is not a DRAM counter.
        h = d // 2
        block = triton.next_power_of_2(h)
        launch = _rmsnorm_swiglu[(args.batch * args.seq,)]

        def fn():
            launch(x, w, y, d, h, block, eps,
                   num_warps=4 if block <= 2048 else 8, enable_fp_fusion=False)

        fn()
        bench_ms = triton.testing.do_bench(fn, warmup=25, rep=100, return_mode='median')
        event_ms = _event_ms(fn, args.event_repeats)
        nbytes = x.numel() * x.element_size() + w.numel() * w.element_size() + y.numel() * y.element_size()
        print(f'D={d:4d} max_abs_err={err:.6g} | '
              f'do_bench {bench_ms:.4f} ms, {nbytes / (bench_ms * 1e6):.2f} GB/s | '
              f'CUDA events {event_ms:.4f} ms, {nbytes / (event_ms * 1e6):.2f} GB/s')


if __name__ == '__main__':
    main()
