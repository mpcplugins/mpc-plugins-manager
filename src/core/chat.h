// MPC Plugins Manager by The Disk King. Copyright (c) 2026 The Disk King. All rights reserved.
// The chatroom's client. It holds ONE connection open to the relay and gets lines as they happen (no asking over and
// over). Nothing connects until the person opens CHAT and joins with a nickname. All work is on its own two threads.
#pragma once
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <mutex>
#include <random>
#include <set>
#include <string>
#include <thread>
#include <vector>

namespace tdk {

// POSTs body to url. bytes(p, n) gets the answer as it arrives; stop() is asked about once a second or more.
using ChatTransport = std::function<bool(const std::string& url, const std::string& body,
                                         const std::function<void(const char*, size_t)>& bytes,
                                         const std::function<bool()>& stop, std::string& error)>;

// The online relay (Cloudflare, Jason's account). Empty = chat is not open.
constexpr const char* kChatRelay = "https://mpc-chat.mpc-chat-relay.workers.dev";

struct ChatMessage { long long id = 0; std::string nick, text; };
struct ChatState
{
    std::vector<ChatMessage> messages;
    std::vector<std::string> online;
    std::set<std::string> muted;
    std::string nick, status;
    bool connected = false, wanted = false, hide = false, available = false, agreed = false, needCode = false;
    bool owner = false;                                    // this MPC belongs to the room's owner: it gets CLEAR CHAT
};

class ChatClient
{
public:
    // folder: "<drive>/MPC Plugins Manager". chat-relay.txt in it points a test MPC at a relay in the house.
    ChatClient(std::filesystem::path folder, ChatTransport transport) : folder_(std::move(folder)), transport_(std::move(transport))
    {
        std::ifstream r(folder_ / "chat-relay.txt");
        std::string line;
        if (r && std::getline(r, line)) relay_ = trim(line);
        if (relay_.empty()) relay_ = kChatRelay;
        if (!allowed(relay_)) relay_.clear();
        while (!relay_.empty() && relay_.back() == '/') relay_.pop_back();
        st_.available = !relay_.empty();
        std::ifstream f(folder_ / "chat.txt");             // key, nickname, hide, muted names
        if (f)
        {
            std::getline(f, key_); key_ = trim(key_);
            std::getline(f, st_.nick); st_.nick = trim(st_.nick);
            std::getline(f, line); line = trim(line);     // "show agreed", "hide agreed", or without agreed
            st_.hide = line.rfind("hide", 0) == 0; st_.agreed = line.find("agreed") != std::string::npos;
            const size_t c = line.find("code="); if (c != std::string::npos) code_ = trim(line.substr(c + 5));   // always last on the line
            while (std::getline(f, line)) if (!trim(line).empty()) st_.muted.insert(trim(line));
        }
        if (key_.size() != 32) key_.clear();
        st_.status = st_.available ? "Name your MPC" : "Chat is not open yet";
    }
    ~ChatClient() { shutdown(); }

    // HTTPS always; plain http only to a computer in the same house (testing).
    static bool allowed(const std::string& u)
    {
        if (u.rfind("https://", 0) == 0) return u.size() > 8;
        if (u.rfind("http://", 0) != 0) return false;
        const std::string host = u.substr(7, u.find_first_of(":/", 7) - 7);
        int a = 0, b = 0, c = 0, d = 0; char extra = 0;
        if (std::sscanf(host.c_str(), "%d.%d.%d.%d%c", &a, &b, &c, &d, &extra) != 4) return false;
        return a == 127 || a == 10 || (a == 192 && b == 168) || (a == 172 && b >= 16 && b <= 31);
    }

    ChatState state() const { std::lock_guard<std::mutex> g(mu_); return st_; }
    unsigned changeCount() const { return changes_.load(); }

    // The room code for an invite-only room, then joining again under the same name.
    void joinWithCode(const std::string& code)
    {
        std::string nick;
        { std::lock_guard<std::mutex> g(mu_); code_ = code; nick = st_.nick; }
        join(nick);
    }
    void join(const std::string& nick)
    {
        std::lock_guard<std::mutex> life(lifeMu_);
        stopThreads();
        {
            std::lock_guard<std::mutex> g(mu_);
            if (!st_.available || !st_.agreed) return;    // opt-in: no yes, no connection
            if (key_.empty()) key_ = newKey();
            st_.nick = nick; st_.wanted = true; st_.needCode = false; st_.status = "Connecting...";
            queue_.clear();
            save();
        }
        ++changes_;
        stop_ = false;
        listener_ = std::thread([this] { listen(); });
        sender_ = std::thread([this] { sendLoop(); });
    }
    // Opt in / opt out. Remembered on this MPC's drive; opting out also hangs up.
    void setAgreed(bool yes)
    {
        if (!yes) leave();
        std::lock_guard<std::mutex> g(mu_);
        st_.agreed = yes;
        st_.status = yes ? "Name your MPC" : "";
        save();
        ++changes_;
    }
    void clearCodeAsk() { std::lock_guard<std::mutex> g(mu_); if (!st_.wanted) st_.needCode = false; }   // CHAT opened again: start at the name
    void leave()
    {
        std::lock_guard<std::mutex> life(lifeMu_);
        const bool was = state().connected;
        stopThreads();
        if (was) goodbye();
        std::lock_guard<std::mutex> g(mu_);
        st_.wanted = st_.connected = false;
        st_.online.clear();
        ++changes_;
    }
    void shutdown()
    {
        std::lock_guard<std::mutex> life(lifeMu_);
        const bool was = state().connected || lastConnected_.load();
        stopThreads();
        if (was) goodbye();
    }

    void say(const std::string& text) { push("/say", "&text=" + encode(text)); }
    void clearRoom() { push("/clear", ""); }               // the relay only does it for the owner's own MPC
    void setHide(bool on)
    {
        { std::lock_guard<std::mutex> g(mu_); st_.hide = on; save(); }
        ++changes_;
        push("/hide", on ? "&hide=1" : "&hide=0");
    }
    bool toggleMute(const std::string& nick)               // only on this MPC; true = now muted
    {
        std::lock_guard<std::mutex> g(mu_);
        bool now = st_.muted.erase(nick) == 0;
        if (now) st_.muted.insert(nick);
        save();
        ++changes_;
        return now;
    }

    static std::string encode(const std::string& s)
    {
        std::string o;
        for (unsigned char c : s)
        {
            if ((c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')) o += (char)c;
            else { char b[4]; std::snprintf(b, sizeof b, "%%%02X", c); o += b; }
        }
        return o;
    }

private:
    void goodbye()                                         // so nobody stays on the list as a ghost; two seconds at most
    {
        lastConnected_ = false;
        std::string error;
        const double t0 = clock();
        transport_(relay_ + "/bye", "key=" + key_, [](const char*, size_t) {}, [&] { return clock() - t0 > 2; }, error);
    }
    struct Job { std::string path, extra; };
    static double clock() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
    static std::string trim(std::string s)
    {
        while (!s.empty() && (unsigned char)s.back() <= ' ') s.pop_back();
        while (!s.empty() && (unsigned char)s.front() <= ' ') s.erase(0, 1);
        return s;
    }
    static std::string newKey()
    {
        std::random_device rd;
        std::string k;
        for (int i = 0; i < 4; ++i) { char b[9]; std::snprintf(b, sizeof b, "%08x", (unsigned)rd()); k += b; }
        return k;
    }
    void save()                                            // call with mu_ held
    {
        std::error_code ec;
        std::filesystem::create_directories(folder_, ec);
        std::ofstream f(folder_ / "chat.txt", std::ios::trunc);
        f << key_ << "\n" << st_.nick << "\n" << (st_.hide ? "hide" : "show") << (st_.agreed ? " agreed" : "") << (code_.empty() ? "" : " code=" + code_) << "\n";
        for (auto& m : st_.muted) f << m << "\n";
    }
    void stopThreads()
    {
        { std::lock_guard<std::mutex> g(mu_); stop_ = true; }
        wake_.notify_all();
        if (listener_.joinable()) listener_.join();
        if (sender_.joinable()) sender_.join();
    }
    void push(const std::string& path, const std::string& extra)
    {
        std::lock_guard<std::mutex> g(mu_);
        if (!st_.connected || queue_.size() > 10) return;
        queue_.push_back({path, extra});
        wake_.notify_all();
    }
    bool nap(double seconds)                               // false = we are stopping
    {
        std::unique_lock<std::mutex> g(mu_);
        wake_.wait_for(g, std::chrono::milliseconds((int)(seconds * 1000)), [this] { return stop_.load(); });
        return !stop_;
    }

    void listen()
    {
        double wait = 2;
        while (!stop_)
        {
            std::string body, buffer, error;
            refused_ = false;
            { std::lock_guard<std::mutex> g(mu_); body = "key=" + key_ + "&nick=" + encode(st_.nick) + "&code=" + encode(code_) + "&hide=" + (st_.hide ? "1" : "0"); st_.messages.clear(); }
            double last = clock();
            const double began = last;
            transport_(relay_ + "/stream", body,
                [&](const char* p, size_t n)
                {
                    last = clock();
                    buffer.append(p, n);
                    size_t e;
                    while ((e = buffer.find('\n')) != std::string::npos) { take(buffer.substr(0, e)); buffer.erase(0, e + 1); }
                    if (buffer.size() > 65536) buffer.clear();
                },
                [&] { return stop_.load() || clock() - last > 70; },   // the relay says something every 25 s
                error);
            {
                std::lock_guard<std::mutex> g(mu_);
                st_.connected = false;
                if (!stop_) lastConnected_ = false;
                st_.online.clear();
                queue_.clear();
                if (refused_) st_.wanted = false;          // the relay said why: status shows it, no trying again
                else if (!stop_) st_.status = "Not connected. Trying again";
            }
            ++changes_;
            if (refused_ || stop_) return;
            if (clock() - began > 60) wait = 2;
            std::random_device rd;                         // spread out, so everybody does not come back at the same moment
            if (!nap(wait + (rd() % 1000) / 1000.0 * wait)) return;
            wait = wait < 60 ? wait * 2 : 60;
        }
    }

    void take(const std::string& line)
    {
        std::vector<std::string> f;
        size_t s = 0;
        for (;;) { size_t e = line.find('\t', s); f.push_back(line.substr(s, e == std::string::npos ? e : e - s)); if (e == std::string::npos) break; s = e + 1; }
        std::lock_guard<std::mutex> g(mu_);
        if (f[0] == "H" && f.size() >= 2) { st_.nick = f[1]; st_.connected = true; st_.owner = false; lastConnected_ = true; st_.status.clear(); }
        else if (f[0] == "M" && f.size() >= 5)
        {
            st_.messages.push_back({std::atoll(f[1].c_str()), f[3].substr(0, 12), f[4].substr(0, 90)});
            if (st_.messages.size() > 50) st_.messages.erase(st_.messages.begin());
        }
        else if (f[0] == "A") st_.owner = true;
        else if (f[0] == "D" && f.size() >= 2)
        {
            const long long id = std::atoll(f[1].c_str());
            for (size_t i = 0; i < st_.messages.size(); ++i) if (st_.messages[i].id == id) { st_.messages.erase(st_.messages.begin() + (long)i); break; }
        }
        else if (f[0] == "O" && f.size() >= 3)
        {
            st_.online.clear();
            size_t a = 0;
            while (a < f[2].size()) { size_t b = f[2].find('|', a); if (b == std::string::npos) b = f[2].size(); st_.online.push_back(f[2].substr(a, b - a)); a = b + 1; }
        }
        else if ((f[0] == "E" || f[0] == "C") && f.size() >= 2) { st_.status = f[1]; st_.needCode = f[0] == "C"; refused_ = true; }
        else return;                                       // P = ping: nothing to show
        ++changes_;
    }

    void sendLoop()
    {
        for (;;)
        {
            Job job; std::string key;
            {
                std::unique_lock<std::mutex> g(mu_);
                const bool work = wake_.wait_for(g, std::chrono::seconds(hereSeconds_), [this] { return stop_.load() || !queue_.empty(); });
                if (stop_) return;
                if (work) { job = queue_.front(); queue_.pop_front(); }
                else if (st_.connected) job.path = "/here";    // "still here", so a pulled plug does not leave a ghost
                else continue;
                key = key_;
            }
            std::string answer, error;
            const double t0 = clock();
            bool ok = transport_(relay_ + job.path, "key=" + key + job.extra,
                                 [&](const char* p, size_t n) { if (answer.size() < 500) answer.append(p, n); },
                                 [&] { return stop_.load() || clock() - t0 > 15; }, error);
            if (stop_) return;
            if (job.path == "/here") continue;
            {
                std::lock_guard<std::mutex> g(mu_);
                if (!ok) st_.status = "Could not send. Try again";
                else if (answer.rfind("E\t", 0) == 0) st_.status = trim(answer.substr(2));
                else st_.status.clear();
            }
            ++changes_;
        }
    }

    const std::filesystem::path folder_;
    ChatTransport transport_;
    int hereSeconds_ = 600;
    std::string relay_, key_, code_;
    mutable std::mutex mu_;
    std::mutex lifeMu_;
    std::condition_variable wake_;
    std::deque<Job> queue_;
    ChatState st_;
    std::thread listener_, sender_;
    std::atomic<bool> stop_{false}, refused_{false}, lastConnected_{false};
    std::atomic<unsigned> changes_{0};
};

} // namespace tdk
