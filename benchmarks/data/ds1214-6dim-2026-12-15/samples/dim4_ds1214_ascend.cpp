// Ascend C fused RMSNorm + SwiGLU forward kernel.
//
// Inputs:
//   x:      [rows, D] BF16
//   weight: [D] BF16
// Output:
//   y:      [rows, D / 2] BF16
//
// The RMS reduction and SiLU(a) * b computation are performed in FP32. The
// reduction divides by the true D, never by the padded block size.

#include <cstdint>
#include "kernel_operator.h"

using namespace AscendC;

namespace fused_rmsnorm_swiglu {

constexpr uint32_t BUFFER_NUM = 2;

struct TilingData {
    uint32_t rows = 0;
    uint32_t d = 0;
    uint32_t halfD = 0;
    uint32_t blockSize = 1;
    uint32_t tileRows = 1;
    float eps = 1.0e-6f;
};

class FusedRmsNormSwiGluKernel {
public:
    __aicore__ inline FusedRmsNormSwiGluKernel() = default;

    __aicore__ inline void Init(
        GM_ADDR x,
        GM_ADDR weight,
        GM_ADDR y,
        const TilingData& tiling) {
        tiling_ = tiling;
        xGm_.SetGlobalBuffer(
            reinterpret_cast<__gm__ bfloat16_t*>(x), tiling_.rows * tiling_.d);
        wGm_.SetGlobalBuffer(
            reinterpret_cast<__gm__ bfloat16_t*>(weight), tiling_.d);
        yGm_.SetGlobalBuffer(
            reinterpret_cast<__gm__ bfloat16_t*>(y),
            tiling_.rows * tiling_.halfD);

        const uint32_t inputElements = tiling_.d;
        const uint32_t outputElements = tiling_.halfD;

        // BUFFER_NUM = 2 provides double buffering for VECIN/VECOUT.
        pipe_.InitBuffer(xQueue_, BUFFER_NUM, inputElements * sizeof(bfloat16_t));
        pipe_.InitBuffer(wQueue_, BUFFER_NUM, inputElements * sizeof(bfloat16_t));
        pipe_.InitBuffer(outQueue_, BUFFER_NUM, outputElements * sizeof(bfloat16_t));
    }

    __aicore__ inline void Process() {
        const uint32_t blockIdx = GetBlockIdx();
        const uint32_t blockCount = GetBlockNum();
        if (blockCount == 0) {
            return;
        }

        const uint32_t rowsPerBlock =
            (tiling_.rows + blockCount - 1) / blockCount;
        const uint32_t rowBegin = blockIdx * rowsPerBlock;
        uint32_t rowEnd = rowBegin + rowsPerBlock;
        if (rowEnd > tiling_.rows) {
            rowEnd = tiling_.rows;
        }
        if (rowBegin >= rowEnd) {
            return;
        }

        for (uint32_t row = rowBegin; row < rowEnd; row += tiling_.tileRows) {
            uint32_t rowCount = tiling_.tileRows;
            if (row + rowCount > rowEnd) {
                rowCount = rowEnd - row;
            }
            CopyIn(row, rowCount);
            Compute(rowCount);
            CopyOut(row, rowCount);
        }
    }

private:
    __aicore__ inline void CopyIn(uint32_t rowStart, uint32_t rowCount) {
        const uint32_t elementCount = rowCount * tiling_.d;

        LocalTensor<bfloat16_t> xLocal =
            xQueue_.AllocTensor<bfloat16_t>();
        DataCopy(xLocal, xGm_[rowStart * tiling_.d], elementCount);
        xQueue_.EnQue(xLocal);

        LocalTensor<bfloat16_t> wLocal =
            wQueue_.AllocTensor<bfloat16_t>();
        DataCopy(wLocal, wGm_, tiling_.d);
        wQueue_.EnQue(wLocal);
    }

    __aicore__ inline void Compute(uint32_t rowCount) {
        LocalTensor<bfloat16_t> xLocal = xQueue_.DeQue<bfloat16_t>();
        LocalTensor<bfloat16_t> wLocal = wQueue_.DeQue<bfloat16_t>();

        // Temporary FP32 vectors are held in local allocator buffers and are
        // released after the row tile has been converted back to BF16.
        LocalTensor<float> xFp32 = pipe_.AllocTensor<float>();
        LocalTensor<float> wFp32 = pipe_.AllocTensor<float>();
        LocalTensor<float> normFp32 = pipe_.AllocTensor<float>();
        LocalTensor<float> squareFp32 = pipe_.AllocTensor<float>();
        LocalTensor<float> reduceFp32 = pipe_.AllocTensor<float>();
        LocalTensor<float> resultFp32 = pipe_.AllocTensor<float>();

        LocalTensor<bfloat16_t> outLocal =
            outQueue_.AllocTensor<bfloat16_t>();

        const uint32_t d = tiling_.d;
        const uint32_t halfD = tiling_.halfD;
        const uint32_t blockSize = tiling_.blockSize;

        for (uint32_t row = 0; row < rowCount; ++row) {
            // BF16 -> FP32 Cast.
            Cast(
                xFp32,
                xLocal[row * d],
                RoundMode::CAST_NONE,
                d);
            Cast(
                wFp32,
                wLocal,
                RoundMode::CAST_NONE,
                d);
            PipeBarrier<PIPE_V>();

            // sum(x^2), then reduce the FP32 squares with ReduceSum.
            Mul(squareFp32, xFp32, xFp32, d);
            PipeBarrier<PIPE_V>();
            ReduceSum(reduceFp32, squareFp32, blockSize);
            PipeBarrier<PIPE_V>();
            float sumSq = reduceFp32.GetValue(0);
            float invRms =
                1.0f / sqrtf(sumSq / static_cast<float>(d) + tiling_.eps);

            // RMSNorm: x * inv_rms * weight, kept in FP32.
            Muls(normFp32, xFp32, invRms, d);
            PipeBarrier<PIPE_V>();
            Mul(normFp32, normFp32, wFp32, d);
            PipeBarrier<PIPE_V>();

            // Form SiLU(a) * b in FP32. The two halves are separate windows
            // in normFp32; the second window is consumed as b and the result
            // is stored into the half-width output.
            LocalTensor<float> aWindow = normFp32;
            LocalTensor<float> bWindow = normFp32[halfD];

            // sigmoid(a) = 1 / (1 + exp(-a))
            Muls(resultFp32, aWindow, -1.0f, halfD);
            PipeBarrier<PIPE_V>();
            Exp(resultFp32, resultFp32, halfD);
            PipeBarrier<PIPE_V>();
            Adds(resultFp32, resultFp32, 1.0f, halfD);
            PipeBarrier<PIPE_V>();
            Div(resultFp32, aWindow, resultFp32, halfD);
            PipeBarrier<PIPE_V>();
            Mul(resultFp32, resultFp32, bWindow, halfD);
            PipeBarrier<PIPE_V>();

            // FP32 -> BF16 Cast.
            Cast(
                outLocal[row * halfD],
                resultFp32,
                RoundMode::CAST_RINT,
                halfD);
            PipeBarrier<PIPE_V>();
        }

        outQueue_.EnQue(outLocal);
        pipe_.ReleaseTensor(resultFp32);
        pipe_.ReleaseTensor(reduceFp32);
        pipe_.ReleaseTensor(squareFp32);
        pipe_.ReleaseTensor(normFp32);
        pipe_.ReleaseTensor(wFp32);
        pipe_.ReleaseTensor(xFp32);
        xQueue_.FreeTensor(xLocal);
        wQueue_.FreeTensor(wLocal);
    }

    __aicore__ inline void CopyOut(uint32_t rowStart, uint32_t rowCount) {
        LocalTensor<bfloat16_t> outLocal =
            outQueue_.DeQue<bfloat16_t>();
        DataCopy(
            yGm_[rowStart * tiling_.halfD],
            outLocal,
            rowCount * tiling_.halfD);
        outQueue_.FreeTensor(outLocal);
    }

    TilingData tiling_;
    TPipe pipe_;
    TQue<QuePosition::VECIN, BUFFER_NUM> xQueue_;
    TQue<QuePosition::VECIN, BUFFER_NUM> wQueue_;
    TQue<QuePosition::VECOUT, BUFFER_NUM> outQueue_;

    GlobalTensor<bfloat16_t> xGm_;
    GlobalTensor<bfloat16_t> wGm_;
    GlobalTensor<bfloat16_t> yGm_;
};

}  // namespace fused_rmsnorm_swiglu

extern "C" __global__ __aicore__ void fused_rmsnorm_swiglu_kernel(
    GM_ADDR x,
    GM_ADDR weight,
    GM_ADDR y,
    fused_rmsnorm_swiglu::TilingData tiling) {
    fused_rmsnorm_swiglu::FusedRmsNormSwiGluKernel kernel;
    kernel.Init(x, weight, y, tiling);
    kernel.Process();
}
