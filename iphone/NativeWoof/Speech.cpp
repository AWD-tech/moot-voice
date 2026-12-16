// Modified C++/Accelerate port of Underdog Woof's runtime.py speech generator.
// Copyright 2026 Conway. Underdog Non-Commercial License 1.0. See LICENSE and NOTICE.
#include "Woof.hpp"
#ifndef ACCELERATE_NEW_LAPACK
#define ACCELERATE_NEW_LAPACK 1
#endif
#include <Accelerate/Accelerate.h>
#include <algorithm>
#include <cmath>
#include <limits>
#include <random>
#include <string_view>

namespace woof {
namespace {
using Vec = std::vector<float>;
constexpr int width = 448, heads = 7, dim = width / heads, ff = 1216;
constexpr int hidden = 320, depth = 4, latent = 32, layers = 8;
constexpr int maxLength = 1100, maxFrames = 750, voiceLength = 16;

void check(const Cancel& cancel) {
    if (cancel && cancel()) throw std::runtime_error("Woof speech cancelled");
}

const Vec& tensor(const Weights& w, const std::string& key, size_t count) {
    const auto it = w.find(key);
    if (it == w.end() || it->second.size() != count)
        throw std::runtime_error("Invalid Woof tensor: " + key);
    return it->second;
}

// All projections have row-major [out, in] weights. Batch the prefix, then
// switch to matrix-vector multiplication for each generated audio frame.
Vec project(const Weights& w, const std::string& key, const Vec& x,
            int in, int out, bool bias = true, float scale = 1.f) {
    if (x.empty() || x.size() % in != 0) throw std::runtime_error("Invalid Woof projection");
    const auto& m = tensor(w, "speech." + key + ".w", out * in);
    const int rows = int(x.size() / in);
    Vec y(rows * out);
    if (rows == 1) {
        cblas_sgemv(CblasRowMajor, CblasNoTrans, out, in, 1.f, m.data(), in,
                    x.data(), 1, 0.f, y.data(), 1);
    } else {
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, rows, out, in, 1.f,
                    x.data(), in, m.data(), in, 0.f, y.data(), out);
    }
    if (scale != 1.f) for (auto& v : y) v *= scale;
    if (bias) {
        const auto& b = tensor(w, "speech." + key + ".b", out);
        for (int i = 0; i < rows; ++i)
            for (int j = 0; j < out; ++j) y[i * out + j] += b[j];
    }
    return y;
}

float inverseRMS(const float* row) {
    return 1.f / std::sqrt(cblas_sdot(width, row, 1, row, 1) / width +
                          std::numeric_limits<float>::epsilon());
}

Vec normalizedProjection(const Weights& w, const std::string& key, const Vec& x, int out) {
    if (x.size() == width)
        return project(w, key, x, width, out, false, inverseRMS(x.data()));
    Vec normalized(x);
    for (size_t i = 0; i < x.size(); i += width) {
        const float scale = inverseRMS(x.data() + i);
        for (int j = 0; j < width; ++j) normalized[i+j] *= scale;
    }
    return project(w, key, normalized, width, out, false);
}

float silu(float x) { return x / (1.f + std::exp(-x)); }

struct Rotary {
    Vec cosine, sine;
    explicit Rotary(int length) : cosine(length * dim/2), sine(length * dim/2) {
        for (int j = 0; j < dim/2; ++j) {
            const float freq = 1.f / std::pow(10000.f, float(2*j) / dim);
            for (int p = 0; p < length; ++p) {
                cosine[p * (dim/2) + j] = std::cos(p * freq);
                sine[p * (dim/2) + j] = std::sin(p * freq);
            }
        }
    }
    void rotate(float* x, int p) const {
        for (int j = 0; j < dim/2; ++j) {
            const int k = p * (dim/2) + j;
            const float a = x[j], b = x[j+dim/2];
            x[j] = a * cosine[k] - b * sine[k];
            x[j+dim/2] = b * cosine[k] + a * sine[k];
        }
    }
};

struct Cache {
    Vec keys, values;
    explicit Cache(int length) : keys(length * width), values(length * width) {}

    Vec attention(Vec qkv, int start, const Rotary& rotary) {
        const int rows = int(qkv.size()) / (3 * width), length = start + rows;
        for (int i = 0; i < rows; ++i) {
            float* row = qkv.data() + i * 3 * width;
            for (int j = 0; j < 2 * width; j += dim) rotary.rotate(row + j, start + i);
            std::copy_n(row + width, width, keys.data() + (start+i) * width);
            std::copy_n(row + 2*width, width, values.data() + (start+i) * width);
        }
        Vec scores(rows * length), output(rows * width);
        for (int head = 0; head < heads; ++head) {
            const int offset = head * dim;
            cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, rows, length, dim,
                        1.f / std::sqrt(float(dim)), qkv.data() + offset, 3 * width,
                        keys.data() + offset, width, 0.f, scores.data(), length);
            for (int i = 0; i < rows; ++i) {
                float* row = scores.data() + i * length;
                const int cap = start + i + 1;
                const float max = *std::max_element(row, row + cap);
                float total = 0;
                for (int j = 0; j < cap; ++j) {
                    row[j] = std::exp(row[j] - max);
                    total += row[j];
                }
                for (int j = 0; j < cap; ++j) row[j] /= total;
                std::fill(row + cap, row + length, 0.f);
            }
            cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, rows, dim, length,
                        1.f, scores.data(), length, values.data() + offset, width,
                        0.f, output.data() + offset, width);
        }
        return output;
    }

    void block(const Weights& w, Vec& x, int layer, int start, const Rotary& rotary) {
        const auto key = "layers." + std::to_string(layer) + ".";
        auto a = attention(normalizedProjection(w, key + "0", x, 3*width), start, rotary);
        auto residual = project(w, key + "1", a, width, width, false);
        for (size_t i = 0; i < x.size(); ++i) x[i] += residual[i];

        auto gu = normalizedProjection(w, key + "2", x, 2*ff);
        Vec gated(gu.size()/2);
        for (size_t i = 0; i < gated.size(); i += ff)
            for (int j = 0; j < ff; ++j)
                gated[i+j] = silu(gu[2*i+j]) * gu[2*i+ff+j];
        residual = project(w, key + "3", gated, ff, width, false);
        for (size_t i = 0; i < x.size(); ++i) x[i] += residual[i];
    }
};

// Match TorchRandn's 24-bit uniform draws and 16-value Box-Muller groups.
// The model's temperature of 0.5 is folded into the returned noise.
Vec drawNoise(std::mt19937& random) {
    Vec result(latent);
    for (int block = 0; block < latent; block += 16) {
        double u[16];
        for (auto& value : u) value = (random() & 0xffffffu) * 0x1p-24;
        for (int j = 0; j < 8; ++j) {
            const double r = std::sqrt(-2.0 * std::log(1.0-u[j]));
            const double theta = 6.283185307179586 * u[j+8];
            result[block+j] = float(r * std::cos(theta)) * .5f;
            result[block+j+8] = float(r * std::sin(theta)) * .5f;
        }
    }
    return result;
}

Vec flow(const Weights& w, const Vec& condition, const Vec& noise) {
    const auto modulation = project(w, "ada", condition, hidden, (3*depth+2) * hidden);
    auto state = project(w, "h_inp", noise, latent, hidden);
    Vec y(hidden);
    for (int i = 0; i <= depth; ++i) {
        const float* params = modulation.data() + i * 3 * hidden;
        double mean = 0;
        for (float v : state) mean += v;
        const float mu = float(mean / hidden);
        float variance = 0;
        for (int j = 0; j < hidden; ++j) {
            y[j] = state[j] - mu;
            variance += y[j] * y[j];
        }
        const float stddev = std::sqrt(variance / hidden + 1e-5f);
        for (int j = 0; j < hidden; ++j)
            y[j] = params[j] + y[j] / stddev * params[j+hidden];
        if (i == depth) break;
        const auto key = "hblocks." + std::to_string(i) + ".";
        auto a = project(w, key+"0", y, hidden, 2*hidden);
        for (auto& value : a) value = silu(value);
        auto b = project(w, key+"1", a, 2*hidden, hidden);
        for (int j = 0; j < hidden; ++j) state[j] += params[j+2*hidden] * b[j];
    }
    auto z = project(w, "h_out", y, hidden, latent);
    for (int j = 0; j < latent; ++j) z[j] += noise[j];
    return z;
}

Vec prefix(const Weights& w, const std::string& text, const std::string& voice) {
    if (voice != "juno" && voice != "mira") throw std::invalid_argument("Unknown Woof voice");
    if (text.empty() || text.size() > maxLength - voiceLength - 2 - 4)
        throw std::invalid_argument("Invalid Woof text length");
    const auto& embeddings = tensor(w, "speech.text_emb", 95 * width);
    auto x = tensor(w, "voices." + voice, voiceLength * width);
    x.reserve((voiceLength + text.size() + 2) * width);
    auto append = [&](int token) {
        const auto start = embeddings.begin() + token * width;
        x.insert(x.end(), start, start + width);
    };
    append(1);
    // Keep two slots reserved for the Euro and pound symbols in the vocabulary.
    constexpr std::string_view chars =
        " abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,!?;:'\"-()&/%$  @#+=*_<>[]";
    for (char c : text) {
        auto index = chars.find(c);
        append(index == std::string_view::npos ? 2 : int(index) + 3);
    }
    const auto& bos = tensor(w, "speech.bos", width);
    x.insert(x.end(), bos.begin(), bos.end());
    return x;
}
} // namespace

std::vector<float> speech(const Weights& w, const std::string& text,
                          const std::string& voice, const Cancel& cancel) {
    check(cancel);
    auto x = prefix(w, text, voice);
    const int n = int(x.size()) / width;
    const int cap = std::min(maxFrames, maxLength - n);
    Rotary rotary(n + cap);
    std::vector<Cache> cache;
    cache.reserve(layers);
    for (int i = 0; i < layers; ++i) {
        check(cancel);
        cache.emplace_back(n + cap);
        cache.back().block(w, x, i, 0, rotary);
    }
    x.erase(x.begin(), x.end() - width);
    std::mt19937 random(0);
    Vec output;
    output.reserve(cap * latent);
    for (int frame = 0; frame < cap; ++frame) {
        check(cancel);
        auto condition = project(w, "ce", x, width, hidden+1, true, inverseRMS(x.data()));
        if (frame > 3 && condition.back() > std::log(9.0)) break;
        condition.pop_back();
        for (auto& v : condition) v = silu(v);
        auto z = flow(w, condition, drawNoise(random));
        for (float value : z) {
            if (!std::isfinite(value)) throw std::runtime_error("Invalid Woof latent");
            output.push_back(value);
        }
        if (frame+1 == cap) break;
        x = project(w, "lat_in", z, latent, width);
        for (int i = 0; i < layers; ++i) cache[i].block(w, x, i, n+frame, rotary);
    }
    return output;
}
} // namespace woof
