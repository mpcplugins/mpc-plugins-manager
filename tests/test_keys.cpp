// Presses every button of the real plugin and checks that each one does its own job (runs on a computer).
// Made after 1.6.0, where 4, I and C on the search keyboard stayed lit and typed nothing: isAction() took them for card buttons.
// Build: zig c++ -std=c++17 -I ../../framework -o test_keys tests/test_keys.cpp
#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
#define private public
#ifndef PLUGIN_SOURCE
#define PLUGIN_SOURCE "../src/MPCPluginsManager.cpp"
#endif
#include PLUGIN_SOURCE
#undef private

static int fails = 0;
static void check(bool ok, const std::string& what) { if (!ok) { ++fails; std::printf("FAIL %s\n", what.c_str()); } }

int main()
{
    auto p = std::make_unique<MPCPluginsManager>();
    p->set(kSearchOpen, 1.0f);
    std::string typed;
    for (int k = 0; k < kNumChars; ++k)
    {
        p->search_.clear();
        p->pressed_ = 0; p->pressed3_ = 0;
        p->setNormalised(kKey0 + k, 1.0f);                       // a finger on the key
        unsigned long long keys = p->pressed3_.exchange(0);
        if (keys) p->handleKeys(keys);
        std::string name(1, kKeyChars[k]);
        check(p->search_ == name, "key " + name + " typed \"" + p->search_ + "\"");
        check(!p->getBool(kKey0 + k), "key " + name + " stays lit");
        check(p->pressed_ == 0, "key " + name + " also pressed another button");
        typed += p->search_;
    }
    std::printf("typed: %s\n", typed.c_str());
    for (int k : {kKeySpace, kKeyDel, kKeyClear, kKeyDone})
    {
        p->pressed_ = 0; p->pressed3_ = 0;
        p->setNormalised(kKey0 + k, 1.0f);
        check(p->pressed3_ == 1ull << k && p->pressed_ == 0, "special key " + std::to_string(k));
    }
    for (int t = 0; t < kMoreTiles; ++t)                         // MORE FROM pictures
    {
        p->pressed_ = 0; p->pressed2_ = 0;
        p->setNormalised(kMOpen + t, 1.0f);
        check(p->pressed2_ == 1u << t && p->pressed_ == 0, "MORE FROM picture " + std::to_string(t + 1));
    }
    for (int c = 0; c < kCards; ++c)                             // the real card buttons still work
    {
        p->pressed_ = 0;
        p->setNormalised(card(c, cAction), 1.0f);
        check(p->pressed_ == 1ull << (40 + c), "card button " + std::to_string(c + 1));
    }
    for (int i = 0; i < kDTexts; ++i)                            // every text on the details page can be shown
    {
        std::string out;
        p->text_[(size_t)(kDText + i)] = "x";
        check(p->formatValue(kDText + i, 0.0f, out) && out == "x", std::string("details text ") + kDTextNames[i]);
    }
    std::printf(fails ? "FAILED %d\n" : "ALL PASS\n", fails);
    return fails ? 1 : 0;
}
