#pragma once
#include <map>

namespace odp {
// Self-test only. No COM device, filesystem, subprocess or real mission.
struct Synthetic final : Transport {
    const Text folder = L"00000000-0000-0000-0000-111111111111";
    const Text target = folder + L".kmz";
    const Request request{L"synthetic", L"volume", folder, "old", Bytes("a\0b\r\n", 5),
                          L"00000000-0000-0000-0000-222222222222"};
    std::map<Text, Objects> tree;
    std::map<Text, Bytes> data{{L"original", request.expected}};
    enum Fault { none, stale, swapped, unsupported, ignored, corrupted, promotion,
                 afterBackup, afterRename, disconnect, foreign, tampered, cleanup,
                 denied, deniedEdited, deniedMoved, deniedSwap, deniedDuplicate,
                 deniedOffline, deniedPromotion, uncertain } fault = none;
    int uploads = 0, renames = 0, serialReads = 0;

    Synthetic() {
        tree[root] = {{L"store", L"Synthetic storage", Kind::storage, request.storage}};
        Text parent = L"store";
        for (auto name : path) {
            tree[parent] = {{name, name, Kind::folder, {}}};
            parent = name;
        }
        tree[parent] = {{L"dir", folder, Kind::folder, {}}};
        tree[L"dir"] = {{L"original", target, Kind::file, {}, request.expected.size()}};
    }

    Text serial() override {
        ++serialReads;
        require(fault != disconnect || serialReads == 1);
        require(fault != deniedOffline || renames < 2);
        return request.serial;
    }
    Objects children(const Text& parent) override { return tree.at(parent); }
    Bytes download(const Object& f) override {
        if (fault == deniedSwap && renames == 2 && f.id == L"original") {
            tree.at(L"dir").front().id = L"other";
            data[L"other"] = request.expected;
        }
        return data.at(f.id);
    }
    Text upload(const Text& parent, const Text& name, const Bytes& bytes) override {
        require(parent == L"dir" && ++uploads == 1);
        tree.at(parent).push_back({L"new", name, Kind::file, {}, bytes.size()});
        data[L"new"] = fault == corrupted ? "bad" : bytes;
        if (fault == stale) data[L"original"] = "changed";
        if (fault == swapped) {
            tree.at(parent).front().id = L"other";
            data[L"other"] = request.expected;
        }
        return L"new";
    }
    void renameFile(const Text& id, const Text& name) override {
        ++renames;
        require(fault != unsupported);
        if (fault == ignored) return;
        if (renames == 2) {
            if (fault == uncertain) checkRename(E_FAIL);
            if (fault == deniedEdited) data.at(id) = "changed";
            if (fault == deniedDuplicate)
                tree.at(L"dir").push_back({L"other", name, Kind::file, {}, request.expected.size()});
            if (fault == denied || fault == deniedEdited || fault == deniedSwap ||
                fault == deniedDuplicate || fault == deniedOffline) checkRename(S_FALSE, E_ACCESSDENIED);
        }
        if (renames == 3 && fault == deniedPromotion) checkRename(E_ACCESSDENIED);
        if (renames == 3 && fault == promotion) throw Failure{};
        if (renames == 3 && fault == foreign) {
            tree.at(L"dir").push_back({L"other", target, Kind::file, {}, 3});
            data[L"other"] = "new";
            throw Failure{};
        }
        require(!find(tree.at(L"dir"), name, Kind::file));
        for (auto& f : tree.at(L"dir")) {
            if (f.id != id) continue;
            f.name = name;
            if (fault == deniedMoved && renames == 2) checkRename(HRESULT_FROM_WIN32(ERROR_WRITE_PROTECT));
            if (fault == afterBackup && renames == 2) throw Failure{};
            if (fault == afterRename && renames == 3) throw Failure{};
            if (fault == tampered && renames == 3) data[L"original"] = "changed";
            return;
        }
        throw Failure{};
    }
    void removeFile(const Text& id) override {
        require(fault != cleanup);
        auto& files = tree.at(L"dir");
        auto f = std::find_if(files.begin(), files.end(), [&](const auto& x) { return x.id == id; });
        require(f != files.end() && f->name != target && data.erase(id) == 1);
        files.erase(f);
    }

    void missing() {
        tree.at(L"dir").clear();
        data.clear();
    }
};

template<class F> void rejects(F action) {
    try { action(); } catch (const Failure&) { return; }
    throw Failure{};
}

inline void selfTest() {
    Synthetic t;
    const auto& r = t.request;
    require(oneDevice({}).empty() && oneDevice({L"one"}) == L"one");
    rejects([] { oneDevice({L"one", L"two"}); });
    require(branded(L"DJI") && branded(L"SZ DJI Technology") && !branded(L"SZ "));
    require(!usbCandidate(LR"(\\?\usb#vid_1234&pid_0000)") &&
            !usbCandidate(LR"(\\?\bth#vid_2ca3&pid_0000)") &&
            usbCandidate(LR"(\\?\USB#VID_2CA3&PID_0000)") && !branded(L"DJImitation"));
    require(quote(L"a\"\\\n中") == "\"a\\\"\\\\\\u000a中\"");
    require(listing(t, L"DJI synthetic") ==
            "[{\"device\":\"DJI synthetic\",\"serial\":\"synthetic\",\"storage\":\"Synthetic storage\","
            "\"storage_id\":\"volume\",\"folder\":\"00000000-0000-0000-0000-111111111111\"}]");
    require(read(t, r) == r.expected && !t.uploads && !t.renames);
    try {
        writeFlight(r, []() -> Synthetic* { throw Failure{}; });
        throw Failure{};
    } catch (const Unchanged&) {}
    auto wrongVolume = r;
    wrongVolume.storage += L"-other";
    try {
        writeFlight(wrongVolume, [&] { return &t; });
        throw Failure{};
    } catch (const Unchanged&) {}
    require(!t.uploads && !t.renames);
    require(writeFlight(r, [&] { return &t; }) == "OK");
    require(read(t, r) == r.replacement && t.data.size() == 1 && t.renames == 3);

    Synthetic empty;
    empty.missing();
    require(listing(empty, L"DJI synthetic") == R"({"empty":"no-flight"})");
    Synthetic hidden;
    hidden.tree.at(L"files").clear();
    require(listing(hidden, L"DJI synthetic") == R"({"empty":"no-folder"})");
    hidden.tree.at(root).clear();
    require(listing(hidden, L"DJI synthetic") == R"({"empty":"no-storage"})");
    require(!hidden.uploads && !hidden.renames && !empty.uploads && !empty.renames);
    try {
        read(empty, r);
        throw Failure{};
    } catch (const Missing&) {}
    rejects([&] { Replacement(empty, r).run(); });
    auto recovery = r;
    recovery.repair = true;
    rejects([&] { Replacement(empty, recovery).run(); });
    rejects([&] { readProof(empty, recovery); });
    require(empty.uploads == 0);
    empty.tree.at(L"dir").push_back({L"proof", proofName(r), Kind::file, {}, 3});
    empty.data[L"proof"] = "bad";
    rejects([&] { Replacement(empty, recovery).run(); });
    empty.data[L"proof"] = recovery.expected;
    require(readProof(empty, recovery) == recovery.expected);
    require(Replacement(empty, recovery).run());
    require(read(empty, r) == r.replacement);
    rejects([&] { Replacement(empty, recovery).run(); });
    Synthetic warning;
    warning.fault = Synthetic::cleanup;
    require(!Replacement(warning, r).run());
    require(read(warning, r) == r.replacement && warning.data.at(L"original") == r.expected);

    Synthetic lost;
    lost.missing();
    lost.fault = Synthetic::disconnect;
    rejects([&] { read(lost, r); });
    for (const Text parent : {Text(root), Text(L"store"), Text(L"waypoint"), Text(L"dir")}) {
        Synthetic ambiguous;
        auto& entries = ambiguous.tree.at(parent);
        auto duplicate = entries.front();
        duplicate.id += L"-other";
        entries.push_back(duplicate);
        rejects([&] { Replacement(ambiguous, r).run(); });
        rejects([&] { discover(ambiguous); });
        require(!ambiguous.uploads);
    }
    Synthetic invalid;
    auto wrong = r;
    wrong.expected = "stale";
    rejects([&] { Replacement(invalid, wrong).run(); });
    wrong = r;
    wrong.serial += L"x";
    rejects([&] { read(invalid, wrong); });
    wrong = r;
    wrong.storage += L"x";
    rejects([&] { read(invalid, wrong); });
    invalid.tree.at(L"dir").front().name = r.folder + L".KMZ";
    rejects([&] { read(invalid, r); });
    invalid.tree.at(L"dir").front().name = invalid.target;
    invalid.tree.at(L"dir").front().kind = Kind::folder;
    rejects([&] { read(invalid, r); });
    invalid.tree.at(L"waypoint").clear();
    rejects([&] { read(invalid, r); });
    rejects([&] { Replacement(invalid, recovery).run(); });
    require(!invalid.uploads);
    Synthetic noId;
    noId.tree.at(root).front().persistent.clear();
    rejects([&] { discover(noId); });
    rejects([&] { checkIdentity(L"00000000"); });

    checkRename(S_OK);
    rejects([] { checkRename(S_FALSE); });
    rejects([] { checkRename(S_OK, E_FAIL); });
    for (auto fault : {Synthetic::denied, Synthetic::deniedEdited, Synthetic::deniedMoved,
                       Synthetic::deniedSwap, Synthetic::deniedDuplicate, Synthetic::deniedOffline,
                       Synthetic::deniedPromotion, Synthetic::uncertain}) {
        Synthetic test;
        test.fault = fault;
        bool unchanged = false;
        rejects([&] {
            try { writeFlight(r, [&] { return &test; }); }
            catch (const Unchanged&) { unchanged = true; throw; }
        });
        require(unchanged == (fault == Synthetic::denied));
        require(test.uploads == 1 && test.renames >= 2);
        if (unchanged)
            require(test.renames == 2 && test.data.size() == 1 && read(test, r) == r.expected);
        if (fault == Synthetic::deniedEdited) require(read(test, r) == "changed");
        if (fault == Synthetic::deniedMoved || fault == Synthetic::deniedPromotion)
            require(test.data.size() == 1 && read(test, r) == r.expected);
    }

    for (auto fault : {Synthetic::stale, Synthetic::swapped, Synthetic::unsupported, Synthetic::ignored,
                       Synthetic::corrupted, Synthetic::promotion, Synthetic::afterBackup,
                       Synthetic::afterRename, Synthetic::foreign, Synthetic::tampered}) {
        Synthetic test;
        test.fault = fault;
        bool unchanged = false;
        rejects([&] {
            try { writeFlight(r, [&] { return &test; }); }
            catch (const Unchanged&) { unchanged = true; throw; }
        });
        require(unchanged == (fault == Synthetic::stale || fault == Synthetic::swapped ||
                fault == Synthetic::unsupported || fault == Synthetic::ignored || fault == Synthetic::corrupted));
        require(test.uploads == 1);
        if (fault == Synthetic::foreign) {
            require(read(test, r) == "new" && test.data.at(L"original") == r.expected);
        } else if (fault == Synthetic::tampered) {
            require(read(test, r) == r.replacement && test.data.at(L"original") == "changed");
        } else {
            require(read(test, r) == (fault == Synthetic::stale ? "changed" : r.expected));
            if (fault != Synthetic::corrupted) require(!test.data.count(L"new"));
            if (fault == Synthetic::swapped) require(test.renames == 1);
            if (fault == Synthetic::promotion || fault == Synthetic::afterRename)
                require(test.data.size() == 1 && test.data.at(L"original") == r.expected);
        }
    }

    auto encode = [](const Bytes& field) {
        auto n = static_cast<uint32_t>(field.size());
        return Bytes(reinterpret_cast<char*>(&n), sizeof(n)) + field;
    };
    auto decode = [](const Bytes& body, const Text& mode) {
        std::istringstream input(body);
        return parse(input, mode);
    };
    const auto prefix = encode(utf8(r.serial)) + encode(utf8(r.storage)) + encode(utf8(r.folder));
    const auto transaction = encode(utf8(r.transaction));
    const auto body = prefix + encode(r.expected) + encode(r.replacement) + transaction;
    require(decode(body, L"replace").replacement == r.replacement);
    require(decode(prefix + encode("") + encode(""), L"read").expected.empty());
    const auto restore = prefix + encode("") + encode(r.replacement) + transaction;
    rejects([&] { decode(restore, L"recover"); });
    require(decode(body, L"repair").repair);
    require(decode(prefix + encode("") + encode("") + transaction, L"proof").transaction == r.transaction);
    rejects([&] { decode(prefix + encode(r.expected) + encode(r.replacement) + encode("../"), L"repair"); });
    require(decode(body, L"recover").expected == r.expected);
    rejects([&] { decode(prefix + encode(r.expected) + encode(""), L"recover"); });
    rejects([&] { decode(restore, L"replace"); });
    rejects([&] { decode(body, L"read"); });
    rejects([&] { decode(body + "!", L"replace"); });
    rejects([&] { decode(body.substr(0, body.size() - 1), L"replace"); });
    rejects([&] { decode(prefix + Bytes(4, '\xff'), L"recover"); });
    rejects([] { fromUtf8("\xff"); });
    require(!uuid(L"../file") && !uuid(L"00000000-0000-0000-0000-11111111111Z"));
}
} // namespace odp
