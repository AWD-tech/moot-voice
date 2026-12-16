// Native C++/Accelerate adaptation of Underdog Woof runtime.py, Copyright 2026 Conway.
// Its audio decoder derives from Kyutai's Mimi (CC BY 4.0). See Woof LICENSE and NOTICE.
// This version keeps the original tensor layouts and streams SEANet in bounded blocks.
#include "Woof.hpp"
#ifndef ACCELERATE_NEW_LAPACK
#define ACCELERATE_NEW_LAPACK 1
#endif
#include <Accelerate/Accelerate.h>
#include <algorithm>
#include <array>
#include <cmath>

namespace woof {
namespace {
using Buffer = std::vector<float>;
constexpr int latent = 32, heads = 8, width = 64, dim = heads * width;
constexpr int window = 250, maxFrames = 750, samplesPerFrame = 960;

void checkpoint(const Cancel& cancel) {
    if (cancel && cancel()) throw std::runtime_error("Woof decoder cancelled");
}

const Buffer& tensor(const Weights& w, const std::string& key, size_t size) {
    const auto it = w.find(key);
    if (it == w.end() || it->second.size() != size)
        throw std::runtime_error("Invalid Woof tensor: " + key);
    return it->second;
}

// W is [outputs, inputs]. A residual, if present, is updated in place.
void project(const Buffer& x, const Buffer& weight, int inputs, int outputs,
             Buffer& result, bool residual = false) {
    int rows = int(x.size()) / inputs;
    if (residual && result.size() != size_t(rows * outputs))
        throw std::runtime_error("Invalid Woof residual shape");
    if (!residual) result.resize(rows * outputs);
    cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, rows, outputs, inputs,
                1.f, x.data(), inputs, weight.data(), inputs,
                residual ? 1.f : 0.f, result.data(), outputs);
}

void addBias(Buffer& x, const Buffer& bias) {
    for (size_t i = 0; i < x.size(); i += bias.size())
        for (size_t j = 0; j < bias.size(); ++j) x[i + j] += bias[j];
}

void normalize(const Buffer& h, const Weights& w, const std::string& prefix, Buffer& y) {
    const auto& scale = tensor(w, prefix + ".0", dim);
    const auto& bias = tensor(w, prefix + ".1", dim);
    y.resize(h.size());
    for (size_t t = 0; t < h.size(); t += dim) {
        float mean, squares;
        vDSP_meanv(h.data() + t, 1, &mean, dim);
        float negative = -mean;
        vDSP_vsadd(h.data() + t, 1, &negative, y.data() + t, 1, dim);
        vDSP_measqv(y.data() + t, 1, &squares, dim);
        float inv = 1.f / std::sqrt(squares + 1.e-5f);
        for (int i = 0; i < dim; ++i) y[t + i] = y[t + i] * inv * scale[i] + bias[i];
    }
}

// Q, K and V share an interleaved [time, 3, heads, width] buffer.
void attend(Buffer& qkv, const Buffer& freq, Buffer& y, const Cancel& cancel) {
    constexpr int pitch = 3 * dim, half = width / 2;
    const int n = int(qkv.size()) / pitch;
    for (int t = 0; t < n; ++t) {
        float angle[half], sn[half], cs[half];
        for (int i = 0; i < half; ++i) angle[i] = t * freq[i];
        vvsincosf(sn, cs, angle, &half);
        for (int h = 0; h < 2 * heads; ++h) {
            float* p = qkv.data() + t * pitch + h * width;
            for (int i = 0; i < half; ++i) {
                const float a = p[i], b = p[i + half];
                p[i] = a * cs[i] - b * sn[i];
                p[i + half] = b * cs[i] + a * sn[i];
            }
        }
    }
    Buffer scores(n * n);
    y.resize(n * dim);
    for (int h = 0; h < heads; ++h) {
        checkpoint(cancel);
        const float* q = qkv.data() + h * width;
        const float* k = q + dim;
        const float* v = k + dim;
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, n, n, width,
                    1.f / std::sqrt(float(width)), q, pitch, k, pitch, 0.f, scores.data(), n);
        for (int t = 0; t < n; ++t) {
            float* row = scores.data() + t * n;
            const int count = std::min(t + 1, window);
            float* first = row + t + 1 - count;
            float* end = row + t + 1;
            std::fill(row, first, 0.f);
            std::fill(end, row + n, 0.f);
            float peak = *std::max_element(first, end);
            for (auto p = first; p != end; ++p) *p -= peak;
            vvexpf(first, first, &count);
            float total;
            vDSP_sve(first, 1, &total, count);
            for (auto p = first; p != end; ++p) *p /= total;
        }
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, width, n,
                    1.f, scores.data(), n, v, pitch, 0.f, y.data() + h * width, dim);
    }
}

void transformer(const Weights& w, Buffer& h, const Cancel& cancel) {
    const auto& freq = tensor(w, "decoder.inv_freq", width / 2);
    constexpr int ff = 2048;
    Buffer y, work;
    for (int layer = 0; layer < 2; ++layer) {
        checkpoint(cancel);
        std::string p = "decoder.tf." + std::to_string(layer) + ".";
        normalize(h, w, p + "ln1", y);
        project(y, tensor(w, p + "qkv", 3 * dim * dim), dim, 3 * dim, work);
        attend(work, freq, y, cancel);
        project(y, tensor(w, p + "o", dim * dim), dim, dim, h, true);
        checkpoint(cancel);
        normalize(h, w, p + "ln2", y);
        project(y, tensor(w, p + "fc1", ff * dim), dim, ff, work);
        for (auto& x : work) x = .5f * x * (1.f + std::erf(x * .7071067811865475f));
        project(work, tensor(w, p + "fc2", dim * ff), ff, dim, h, true);
    }
}

void elu(Buffer& x) {
    constexpr int block = 1024;
    float negative[block];
    for (int i = 0; i < int(x.size()); i += block) {
        const int n = std::min(block, int(x.size()) - i);
        for (int j = 0; j < n; ++j) negative[j] = std::min(0.f, x[i + j]);
        vvexpm1f(negative, negative, &n);
        for (int j = 0; j < n; ++j) x[i + j] = std::max(x[i + j], 0.f) + negative[j];
    }
}

// Pack each causal input window as [channel, tap] to match the stored kernel.
// History holds K-1 input frames from the preceding block, initially zero.
template<int K>
Buffer conv(const Weights& w, const std::string& path, const Buffer& x,
            int in, int out, Buffer& history) {
    const int n = int(x.size()) / in;
    const int before = (K - 1) * in;
    history.resize(before);
    Buffer packed(n * in * K);
    for (int t = 0; t < n; ++t) {
        const float* taps[K];
        for (int j = 0; j < K; ++j) {
            int offset = (t + j) * in;
            taps[j] = offset < before ? history.data() + offset : x.data() + (offset - before);
        }
        float* dest = packed.data() + t * in * K;
        for (int c = 0; c < in; ++c)
            for (int j = 0; j < K; ++j) *dest++ = taps[j][c];
    }
    if (n < K - 1) {
        std::move(history.begin() + n * in, history.end(), history.begin());
        std::copy(x.begin(), x.end(), history.end() - n * in);
    } else {
        std::copy(x.end() - before, x.end(), history.begin());
    }
    Buffer result;
    project(packed, tensor(w, path + ".w", out * in * K), in * K, out, result);
    addBias(result, tensor(w, path + ".b", out));
    return result;
}

// A stride-s transposed convolution has 2s taps. Add its trailing half to
// the next row, carrying only that overlap across block boundaries.
Buffer upsample(const Weights& w, const std::string& path, const Buffer& x,
                int in, int stride, Buffer& carry) {
    const int n = int(x.size()) / in, out = in / 2;
    const int cols = out * 2 * stride;
    const auto& weight = tensor(w, path + ".w", in * cols);
    const auto& bias = tensor(w, path + ".b", out);
    Buffer z(n * cols), result(n * stride * out);
    cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, cols, in,
                1.f, x.data(), in, weight.data(), cols, 0.f, z.data(), cols);
    carry.resize(stride * out);
    for (int t = 0; t < n; ++t) {
        for (int c = 0; c < out; ++c) {
            const float* taps = z.data() + t * cols + c * 2 * stride;
            for (int j = 0; j < stride; ++j) {
                const int index = j * out + c;
                result[t * stride * out + index] = taps[j] + bias[c] + carry[index];
                carry[index] = taps[j + stride];
            }
        }
    }
    return result;
}

Buffer seanet(const Weights& w, const Buffer& h, const Cancel& cancel) {
    constexpr int strides[] = {8, 6, 5, 4};
    constexpr int chunk = 8;
    const int frames = int(h.size()) / dim;
    Buffer pcm, initialHistory, finalHistory;
    pcm.reserve(frames * samplesPerFrame);
    std::array<Buffer, 4> carry, residualHistory;
    for (int t = 0; t < frames; t += chunk) {
        checkpoint(cancel);
        const int end = std::min(frames, t + chunk);
        Buffer x(h.begin() + t * dim, h.begin() + end * dim);
        x = conv<7>(w, "decoder.seanet.0.1", x, dim, 768, initialHistory);
        int channels = 768;
        for (int stage = 0; stage < 4; ++stage) {
            checkpoint(cancel);
            const int index = 2 + stage * 3;
            const auto up = "decoder.seanet." + std::to_string(index) + ".1";
            const auto res = "decoder.seanet." + std::to_string(index + 1) + ".1";
            elu(x);
            x = upsample(w, up, x, channels, strides[stage], carry[stage]);
            channels /= 2;
            checkpoint(cancel);
            Buffer y = x;
            elu(y);
            y = conv<3>(w, res + ".0", y, channels, channels / 2, residualHistory[stage]);
            elu(y);
            checkpoint(cancel);
            addBias(x, tensor(w, res + ".1.b", channels));
            project(y, tensor(w, res + ".1.w", channels * (channels / 2)),
                    channels / 2, channels, x, true);
        }
        checkpoint(cancel);
        elu(x);
        auto block = conv<3>(w, "decoder.seanet.14.1", x, channels, 1, finalHistory);
        pcm.insert(pcm.end(), block.begin(), block.end());
    }
    checkpoint(cancel);
    return pcm;
}
} // namespace

std::vector<float> decode(const Weights& w, const std::vector<float>& latents, const Cancel& cancel) {
    checkpoint(cancel);
    if (latents.empty()) return {};
    if (latents.size() % latent || latents.size() > maxFrames * latent)
        throw std::runtime_error("Invalid Woof latent sequence");
    const auto& stddev = tensor(w, "std", latent);
    const auto& mean = tensor(w, "mean", latent);
    Buffer x(latents), h;
    for (size_t i = 0; i < x.size(); ++i)
        x[i] = x[i] * stddev[i % latent] + mean[i % latent];
    project(x, tensor(w, "decoder.inp.0", dim * latent), latent, dim, h);
    addBias(h, tensor(w, "decoder.inp.1", dim));
    transformer(w, h, cancel);
    return seanet(w, h, cancel);
}
} // namespace woof
