#include "Woof.hpp"
#include "WoofBridge.h"
#include <atomic>
#include <cmath>
#include <cstring>
#include <fstream>
#include <mutex>
#include <memory>
#include <CommonCrypto/CommonDigest.h>

namespace woof {
// Both the shapes and the fixed layer counts are specific to this checked model.
// Hash the same bytes the renderer uses before exposing any weights.
Weights load(const char* path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file || file.tellg() != 152396240) throw std::runtime_error("Missing Woof model");
    file.seekg(0);
    CC_SHA256_CTX hash;
    CC_SHA256_Init(&hash);
    auto read = [&](void *dst, uint32_t size) {
        if (!file.read(static_cast<char*>(dst), size)) throw std::runtime_error("Short Woof resource");
        CC_SHA256_Update(&hash, dst, size);
    };
    auto next = [&]() { uint32_t n; read(&n, 4); return n; };
    if (next() != 0x3146574d || next() != 111) throw std::runtime_error("Unknown Woof file");
    Weights result;
    for (int i=0; i<111; ++i) {
        auto size=next(), n=next();
        if (size==0 || size>256 || n>16000000) throw std::runtime_error("Invalid tensor");
        std::string name(size,0);
        read(name.data(), size);
        auto& v = result[name];
        v.resize(n);
        read(v.data(), n*4);
    }
    unsigned char digest[32];
    CC_SHA256_Final(digest, &hash);
    constexpr unsigned char expected[32]={0x53,0xb4,0xb2,0x05,0xce,0xe8,0x47,0xfb,0x9a,0x5c,0x99,0x91,0xf6,0x69,0x10,0x0c,0x7e,0xd6,0x42,0x03,0x84,0xcd,0xc5,0xed,0x79,0x62,0x52,0x65,0x79,0xf0,0xcc,0xae};
    if (memcmp(digest,expected,32)!=0) throw std::runtime_error("Incorrect Woof weights");
    return result;
}
}

namespace {
std::atomic<uint64_t> generation{0};
std::mutex renderMutex;
}
uint64_t moot_woof_token() { return ++generation; }
void moot_woof_cancel(uint64_t token) { generation.compare_exchange_strong(token,token+1); }
void moot_woof_free(float *samples) { delete[] samples; }

float *moot_woof_render(uint64_t token, const char *path, const char *text, const char *voice, int32_t *count) {
    if (!path || !text || !voice || !count || !*text || strlen(text)>200 ||
        (strcmp(voice,"juno") && strcmp(voice,"mira"))) return nullptr;
    *count=0;
    try {
        const woof::Cancel cancel=[token]{return generation.load()!=token;};
        std::lock_guard<std::mutex> lock(renderMutex);
        if (cancel()) return nullptr;
        static const auto weights=woof::load(path);
        auto frames=woof::speech(weights,text,voice,cancel);
        if (cancel() || frames.empty() || frames.size()%32 || frames.size()>750*32) return nullptr;
        auto audio=woof::decode(weights,frames,cancel);
        if (cancel() || audio.empty() || audio.size()>750*960) return nullptr;
        auto samples=std::make_unique<float[]>(audio.size());
        float peak=0;
        for (size_t i=0; i<audio.size(); ++i) {
            if (!std::isfinite(audio[i])) return nullptr;
            peak=std::max(peak,std::abs(audio[i]));
            samples[i]=std::max(-1.f,std::min(1.f,audio[i]));
        }
        if (peak<0.0001f) return nullptr;
        *count=static_cast<int32_t>(audio.size());
        return samples.release();
    } catch (...) { return nullptr; }
}
