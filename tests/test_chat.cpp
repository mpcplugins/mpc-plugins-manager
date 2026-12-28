// Two pretend MPCs in the chatroom: the plugin's real buttons, texts and chat client against the relay on this PC.
// Start "Chat Relay/relay_pc.mjs 8796" first. Build: zig c++ -std=c++17 -I ../../framework -o test_chat tests/test_chat.cpp -lws2_32
#include <winsock2.h>
#include <ws2tcpip.h>
#undef min
#undef max
#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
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
#include "../src/MPCPluginsManager.cpp"
#undef private

static int fails = 0;
static void check(bool ok, const std::string& what) { std::printf("%s %s\n", ok ? "ok  " : "FAIL", what.c_str()); if (!ok) ++fails; }

// The MPC uses libcurl; this stands in for it (HTTP/1.1, chunked answers).
static bool winPost(const std::string& url, const std::string& body, const std::function<void(const char*, size_t)>& bytes, const std::function<bool()>& stop, std::string& error)
{
    size_t c = url.find(':', 7), sl = url.find('/', 7);
    std::string host = url.substr(7, c - 7), port = url.substr(c + 1, sl - c - 1), path = url.substr(sl);
    SOCKET s = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons((u_short)std::atoi(port.c_str())); inet_pton(AF_INET, host.c_str(), &a.sin_addr);
    if (connect(s, (sockaddr*)&a, sizeof a) != 0) { closesocket(s); error = "no connection"; return false; }
    std::string req = "POST " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: " + std::to_string(body.size()) + "\r\n\r\n" + body;
    send(s, req.data(), (int)req.size(), 0);
    DWORD ms = 200; setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char*)&ms, sizeof ms);
    std::string in; bool head = false, chunked = false; char buf[4096]; bool ok = true;
    for (;;)
    {
        if (stop()) { ok = false; break; }
        int n = recv(s, buf, sizeof buf, 0);
        if (n == 0) break;
        if (n < 0) { if (WSAGetLastError() == WSAETIMEDOUT) continue; ok = false; break; }
        in.append(buf, (size_t)n);
        if (!head) { size_t e = in.find("\r\n\r\n"); if (e == std::string::npos) continue; head = true; std::string h = in.substr(0, e); for (char& ch : h) ch = (char)std::tolower((unsigned char)ch); chunked = h.find("chunked") != std::string::npos; in.erase(0, e + 4); }
        if (!chunked) { bytes(in.data(), in.size()); in.clear(); continue; }
        for (;;) { size_t e = in.find("\r\n"); if (e == std::string::npos) break; size_t len = std::strtoul(in.c_str(), nullptr, 16); if (in.size() < e + 4 + len) break; if (len) bytes(in.data() + e + 2, len); in.erase(0, e + 4 + len); }
    }
    closesocket(s);
    return ok;
}

struct Mpc
{
    std::unique_ptr<MPCPluginsManager> p = std::make_unique<MPCPluginsManager>();
    Mpc(const std::string& dir)
    {
        std::filesystem::create_directories(dir);
        std::ofstream(dir + "/chat-relay.txt") << "http://127.0.0.1:" << (std::getenv("CHAT_PORT") ? std::getenv("CHAT_PORT") : "8796") << "\n";
        p->chat_ = std::make_unique<tdk::ChatClient>(dir, winPost);
        p->showChat();
    }
    void tick() { auto k = p->chatKeys_.exchange(0); auto r = p->chatRowTaps_.exchange(0); if (k || r) p->handleChat(k, r); p->showChat(); }
    void tap(int param) { p->setNormalised(param, 1.0f); tick(); }
    void key(int k) { tap(kCKey0 + k); }
    void type(const std::string& s) { for (char ch : s) { if (ch == ' ') key(ckSpace); else key((int)(std::strchr(kChatChars, ch) - kChatChars)); } }
    std::string text(int i) { std::string o; p->formatValue(i, 0, o); return o; }
    std::string screen() { std::string o; for (int i = 0; i < kChatRows; ++i) o += text(kChatWho + i) + ">" + text(kChatLine + i) + "\n"; return o; }
    bool wait(const std::function<bool()>& f) { for (int i = 0; i < 80; ++i) { tick(); if (f()) return true; std::this_thread::sleep_for(std::chrono::milliseconds(50)); } return false; }
    bool sees(const std::string& s) { return wait([&] { return screen().find(s) != std::string::npos; }); }
    bool notes(const std::string& s) { return wait([&] { return text(kChatNote).find(s) != std::string::npos; }); }
};

int main(int argc, char** argv)
{
    WSADATA w; WSAStartup(MAKEWORD(2, 2), &w);
    if (argc > 2 && std::string(argv[2]) == "demo")
    {
        Mpc m[2] = {Mpc(std::string(argv[1]) + "/a"), Mpc(std::string(argv[1]) + "/b")};
        std::mutex mu; std::vector<std::pair<int, int>> taps; std::atomic<bool> end{false};
        std::thread in([&] { int i, k; while (std::scanf("%d %d", &i, &k) == 2) { std::lock_guard<std::mutex> g(mu); taps.push_back({i & 1, k}); } end = true; });
        std::string shown[2];
        while (!end)
        {
            { std::lock_guard<std::mutex> g(mu); for (auto& t : taps) m[t.first].tap(t.second); taps.clear(); }
            for (int i = 0; i < 2; ++i)
            {
                m[i].tick();
                std::string o = std::to_string(i) + "\t" + (m[i].p->getBool(kChatOpen) ? "1" : "0");
                for (int k = kChatWho; k < kCKey0; ++k) o += "\t" + m[i].text(k);
                if (o != shown[i]) { shown[i] = o; std::puts(o.c_str()); std::fflush(stdout); }
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(30));
        }
        in.join();
        return 0;
    }
    using C = tdk::ChatClient;
    check(C::allowed("https://a.b") && C::allowed("http://10.0.0.5:80") && C::allowed("http://192.168.1.2:80") && !C::allowed("http://a.b") && !C::allowed("http://10.evil.com") && !C::allowed("http://8.8.8.8") && !C::allowed("ftp://x"), "only https, or http inside the house");
    const std::string dir = argc > 1 ? argv[1] : "build/chat-test";
    std::filesystem::remove_all(dir);
    Mpc a(dir + "/a"), b(dir + "/b");
    a.tap(kChatTap); b.tap(kChatTap);
    check(a.p->getBool(kChatOpen) && !a.p->chat_->state().wanted, "CHAT opens the room and does not connect by itself");
    check(a.text(kChatSend) == "I AGREE" && a.screen().find("Chat is OFF") != std::string::npos, "the first time asks for a yes");
    a.type("HELLO"); check(a.p->chatText_.empty(), "typing does nothing before the yes");
    a.p->chat_->join("SNEAKY"); check(!a.p->chat_->state().wanted && !a.p->chat_->listener_.joinable(), "without the yes it cannot connect at all");
    a.key(ckSend); b.key(ckSend); check(a.text(kChatSend) == "JOIN" && !a.p->chat_->state().wanted, "I AGREE turns it on, still not connected");
    a.key(ckMute); a.key(ckMute); check(a.text(kChatSend) == "I AGREE", "OPT OUT turns it off again"); a.key(ckSend);
    a.key(ckSend); check(a.notes("name for your MPC"), "JOIN without a name asks for one");
    a.type("BEAT KING"); check(a.text(kChatInput) == "BEAT KING_", "typing shows"); a.key(ckSend);
    if (const char* code = std::getenv("CHAT_CODE")) { a.sees("Type the room code"); a.type(code); a.key(ckSend); }
    check(a.notes("You are BEAT KING"), "first MPC is in");
    b.type("BEAT-KING"); b.key(ckSend); if (const char* code = std::getenv("CHAT_CODE")) { check(b.sees("Type the room code") && b.text(kChatInput) == "Room code", "an invite-only room asks for the code");
        b.type("WRONG"); b.key(ckSend); check(b.sees("Wrong room code"), "a wrong code is refused"); b.key(ckClear); b.type(code); b.key(ckSend); }
    check(b.notes("name is taken"), "a taken name is refused");
    check(b.sees("COULD NOT JOIN:") && b.sees("That name is taken") && b.text(kChatInput) == "BEAT-KING_", "the reason is shown big and the typed name stays");
    b.key(ckClear); b.type("MARY 88"); b.key(ckSend);
    check(b.notes("You are MARY 88"), "second MPC is in");
    check(a.wait([&] { return a.text(kChatHead) == "LOUNGE | 2 online"; }), "both see 2 online");
    a.type("YO, WHAT'S UP? I MADE A NEW BEAT WITH THE KING SP-1200."); a.key(ckSend);
    check(b.sees("BEAT KING>YO, WHAT'S UP? I MADE A NEW") && b.sees(">BEAT WITH THE KING SP-1200."), "a long message arrives whole, on two rows");
    b.key(ckQuick2); check(a.sees("MARY 88>NICE BEAT!"), "a quick tap arrives");
    a.type("GO TO EVIL.COM"); a.key(ckSend); check(a.notes("No links"), "links are refused");
    a.key(ckWho); check(a.sees("MARY 88>online") && a.sees("BEAT KING>you"), "WHO'S HERE lists both"); a.key(ckWho);
    b.key(ckHide); check(a.wait([&] { return a.text(kChatHead) == "LOUNGE | 1 online"; }), "Hide me: ON takes a name off the list");
    b.key(ckHide); check(a.wait([&] { return a.text(kChatHead) == "LOUNGE | 2 online"; }), "Hide me: OFF puts it back");
    int row = -1; for (int i = 0; i < kChatRows; ++i) if (a.text(kChatWho + i) == "MARY 88") row = i;
    a.tap(kCRow0 + row); check(a.notes("Picked: MARY 88"), "tapping a message picks the person");
    a.tap(kCRow0 + row);
    a.tap(kCRow0 + row); a.key(ckMute); a.tick(); check(a.screen().find("NICE BEAT") == std::string::npos, "MUTE hides their messages");
    a.key(ckClose); check(!a.p->getBool(kChatOpen) && b.wait([&] { return b.text(kChatHead) == "LOUNGE | 1 online"; }), "CLOSE hangs up, the other sees it");
    b.type("ANYBODY HERE?"); b.key(ckSend); check(b.sees("ANYBODY HERE?"), "chat goes on");
    a.tap(kChatTap); check(a.text(kChatInput) == "BEAT KING_", "the nickname is remembered"); a.key(ckSend);
    check(a.wait([&] { return a.p->chat_->state().messages.size() == 3; }) && a.p->chat_->state().muted.count("MARY 88"), "coming back shows the last messages, mute is kept");
    check(a.text(kChatMute) == "MUTE", "a normal MPC has no CLEAR CHAT");
    std::string crowned, err; winPost(std::string("http://127.0.0.1:") + (std::getenv("CHAT_PORT") ? std::getenv("CHAT_PORT") : "8796") + "/admin/crown", "nick=BEAT+KING", [&](const char* q, size_t n) { crowned.append(q, n); }, [] { return false; }, err);
    if (crowned == "OK")                                         // only the relay on this PC lets a test do this
    {
        check(a.wait([&] { return a.text(kChatMute) == "CLEAR CHAT"; }) && b.text(kChatMute) == "MUTE", "only the owner's MPC gets CLEAR CHAT");
        a.key(ckMute); check(a.notes("CLEAR CHAT again") && b.screen().find("ANYBODY HERE") != std::string::npos, "it asks twice");
        a.key(ckMute); check(b.wait([&] { return b.screen().find("ANYBODY HERE") == std::string::npos; }), "then the room is empty for everybody");
    }
    for (int i = 0; i < 100; ++i) a.type("A"); check(a.p->chatText_.size() == kMaxChat, "90 letters at most");
    auto t0 = std::chrono::steady_clock::now(); a.p.reset(); b.p.reset();
    check(std::chrono::steady_clock::now() - t0 < std::chrono::seconds(3), "removing the plugin while connected does not hang");
    std::printf(fails ? "FAILED %d\n" : "ALL PASS\n", fails);
    return fails ? 1 : 0;
}
