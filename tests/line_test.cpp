// Runs ON the MPC: the Manager's chat client with the MPC's own libcurl. line_test <folder> <seconds>
#include "../src/core/platform.h"
#include "../src/core/chat.h"
int main(int, char** v)
{
    tdk::ChatClient c(v[1], [](const std::string& u, const std::string& b, const std::function<void(const char*, size_t)>& bytes, const std::function<bool()>& stop, std::string& e)
        { bool ok = tdk::Curl::get().chat(u, b, bytes, stop, e); if (!ok) std::printf("transport: %s\n", e.c_str()); return ok; });
    c.join("NO YES"); std::printf("connects without a yes: %s\n", c.state().wanted ? "YES (BAD)" : "no (good)");
    c.setAgreed(true); c.join("LIVE III TEST");
    const int secs = std::atoi(v[2]); int up = 0, down = 0;
    for (int i = 0; i < secs * 2; ++i)
    {
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
        auto s = c.state(); (s.connected ? up : down)++;
        if (i == 4) c.say("HELLO FROM THE REAL MPC!");
        if (i == secs * 2 - 4) c.say("STILL HERE.");
    }
    auto s = c.state();
    std::printf("connected %d of %d checks, name %s, online %d, status '%s'\n", up, up + down, s.nick.c_str(), (int)s.online.size(), s.status.c_str());
    for (auto& m : s.messages) std::printf("  %s: %s\n", m.nick.c_str(), m.text.c_str());
    auto t = std::chrono::steady_clock::now(); c.shutdown();
    std::printf("hang up took %d ms\n", (int)std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t).count());
}
