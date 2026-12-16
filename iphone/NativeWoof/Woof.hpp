#pragma once
#include <vector>
#include <string>
#include <functional>
#include <stdexcept>
#include <unordered_map>
namespace woof {
using Weights = std::unordered_map<std::string,std::vector<float>>;
using Cancel = std::function<bool()>;
Weights load(const char* path);
std::vector<float> speech(const Weights&, const std::string&, const std::string&, const Cancel&);
std::vector<float> decode(const Weights&, const std::vector<float>&, const Cancel&);
}
