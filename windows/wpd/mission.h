#pragma once

#include <windows.h>
#include <algorithm>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace odp {
using Text = std::wstring;
using Bytes = std::string;
constexpr size_t limit = 20 * 1024 * 1024;
constexpr size_t identityLimit = 4096;
constexpr wchar_t root[] = L"DEVICE";
constexpr const wchar_t* path[] = {L"Android", L"data", L"dji.go.v5", L"files", L"waypoint"};

struct Failure {};
struct Unchanged : Failure {};
struct RenameDenied : Failure {};
struct Missing {};
inline void require(bool condition) {
    if (!condition) throw Failure{};
}

inline bool uuid(const Text& s) {
    if (s.size() != 36) return false;
    for (size_t i = 0; i < s.size(); ++i) {
        if (i == 8 || i == 13 || i == 18 || i == 23) {
            if (s[i] != L'-') return false;
        } else if (!wcschr(L"0123456789abcdefABCDEF", s[i]) || !s[i]) return false;
    }
    return true;
}

inline bool sameIgnoringCase(const Text& a, const Text& b) {
    const int result = CompareStringOrdinal(a.c_str(), -1, b.c_str(), -1, TRUE);
    require(result != 0);
    return result == CSTR_EQUAL;
}

inline void checkIdentity(const Text& id) {
    require(!id.empty() && id.size() <= identityLimit && !iswspace(id.front()) &&
            !iswspace(id.back()) && !sameIgnoringCase(id, L"unknown") &&
            !sameIgnoringCase(id, L"none") && !sameIgnoringCase(id, L"null") &&
            id.find_first_not_of(L"0-{} ") != Text::npos);
    for (auto c : id) require(c >= 32 && c != 127);
}

struct Request {
    Text serial, storage, folder;
    Bytes expected, replacement;
    Text transaction;
    bool repair = false;
};

enum class Kind { storage, folder, file, other };
struct Object {
    Text id, name;
    Kind kind;
    Text persistent;
    unsigned long long size = 0;
};
using Objects = std::vector<Object>;

struct Transport {
    virtual ~Transport() = default;
    virtual Text serial() = 0;
    virtual Objects children(const Text& parent) = 0;
    virtual Bytes download(const Object& file) = 0;
    virtual Text upload(const Text& parent, const Text& name, const Bytes& bytes) = 0;
    virtual void renameFile(const Text& id, const Text& name) = 0;
    virtual void removeFile(const Text& id) = 0;
};

inline Objects volumes(Transport& t) {
    auto all = t.children(root);
    std::set<Text> identities;
    for (const auto& v : all) {
        if (v.kind != Kind::storage) continue;
        checkIdentity(v.persistent);
        require(identities.insert(v.persistent).second);
    }
    return all;
}

// Never choose between a case alias and an exact match, even on a device
// that normally exposes case-sensitive names.
inline std::optional<Object> find(const Objects& items, const Text& name, Kind kind) {
    std::optional<Object> result;
    for (const auto& item : items) {
        if (!sameIgnoringCase(item.name, name)) continue;
        require(!result && item.name == name && item.kind == kind);
        result = item;
    }
    return result;
}

inline Text waypoint(Transport& t, Text parent) {
    for (const auto* name : path) {
        const auto child = find(t.children(parent), name, Kind::folder);
        if (!child) return {};
        parent = child->id;
    }
    return parent;
}

inline Text resolve(Transport& t, const Request& r) {
    require(t.serial() == r.serial);
    for (const auto& v : volumes(t)) {
        if (v.kind != Kind::storage || v.persistent != r.storage) continue;
        const auto base = waypoint(t, v.id);
        require(!base.empty());
        const auto folder = find(t.children(base), r.folder, Kind::folder);
        require(folder.has_value());
        return folder->id;
    }
    throw Failure{};
}

struct Slot {
    Text storage, persistent, folder;
};

struct Discovery {
    std::vector<Slot> slots;
    bool storage = false, folder = false;
};

inline Discovery discover(Transport& t) {
    Discovery scan;
    for (const auto& v : volumes(t)) {
        if (v.kind != Kind::storage) continue;
        scan.storage = true;
        const auto base = waypoint(t, v.id);
        if (base.empty()) continue;
        scan.folder = true;
        const auto folders = t.children(base);
        for (const auto& f : folders) {
            if (!uuid(f.name)) continue;
            find(folders, f.name, Kind::folder);
            const auto file = find(t.children(f.id), f.name + L".kmz", Kind::file);
            if (file && file->size > 0 && file->size <= limit)
                scan.slots.push_back({v.name, v.persistent, f.name});
        }
    }
    return scan;
}

inline Bytes read(Transport& t, const Request& r) {
    const Text parent = resolve(t, r);
    const Text name = r.folder + L".kmz";
    const auto file = find(t.children(parent), name, Kind::file);
    if (!file) {
        // A missing directory, an incomplete enumeration or a disconnect
        // must never authorize an expected-empty recovery.
        require(resolve(t, r) == parent && !find(t.children(parent), name, Kind::file));
        require(t.serial() == r.serial);
        throw Missing{};
    }
    return t.download(*file);
}

inline Text proofName(const Request& r) {
    require(uuid(r.transaction));
    return L"rollback-" + r.transaction + L".kmz";
}

inline Bytes readProof(Transport& t, const Request& r) {
    const auto items = t.children(resolve(t, r));
    require(!find(items, r.folder + L".kmz", Kind::file));
    const auto previous = find(items, proofName(r), Kind::file);
    require(previous.has_value());
    return t.download(*previous);
}

inline Text uniqueSuffix() {
    GUID guid{};
    wchar_t text[39]{};
    require(CoCreateGuid(&guid) == S_OK && StringFromGUID2(guid, text, 39) == 39);
    return Text(text + 1, 36) + L".kmz";
}

// All object IDs below are scoped to this one open session. Never use them
// to choose a device or volume in another process.
class Replacement {
    Transport& t;
    const Request& r;
    const Text parent, target, stage, ready, backup;
    Text originalId, newId, proofId;
    bool attempted = false;

    auto lookup(const Text& name) {
        return find(t.children(parent), name, Kind::file);
    }

    void verify(const Text& name, const Text& id, const Bytes& bytes) {
        const auto f = lookup(name);
        require(f && f->id == id && t.download(*f) == bytes);
    }

    void checkOriginal() {
        require(resolve(t, r) == parent);
        if (r.repair) {
            verify(backup, proofId, r.expected);
            require(!lookup(target));
        } else verify(target, originalId, r.expected);
    }

    void move(const Text& from, const Text& to, const Text& id, const Bytes& bytes) {
        verify(from, id, bytes);
        // Recheck both names after the potentially long download.
        const auto items = t.children(parent);
        const auto source = find(items, from, Kind::file);
        require(source && source->id == id && !find(items, to, Kind::file));
        if (from == target || to == target) attempted = true;
        try {
            t.renameFile(id, to);
        } catch (const RenameDenied&) {
            // A driver can report failure after changing the name. Only an
            // explicit refusal of the initial displacement can be retried,
            // after confirming the same object and bytes on the same device.
            if (from == target && to == backup && !lookup(backup)) {
                checkOriginal();
                const auto after = t.children(parent);
                const auto saved = find(after, target, Kind::file);
                if (saved && saved->id == originalId && !find(after, backup, Kind::file))
                    attempted = false;
            }
            throw;
        }
        verify(to, id, bytes);
        require(!lookup(from));
    }

    void rollback() {
        // SetValues may report an error after a successful rename. Inspect
        // the observed state before deciding whether it is safe to undo it.
        require(resolve(t, r) == parent);
        if (attempted && !originalId.empty() && lookup(backup)) {
            verify(backup, originalId, r.expected);
            if (lookup(target)) move(target, ready, newId, r.replacement);
            move(backup, target, originalId, r.expected);
            checkOriginal();
        }
        // A concurrent edit can invalidate the original precondition. Only
        // our exact, independently verified staging object may be cleaned up.
        for (const auto& name : {stage, ready}) {
            if (!lookup(name)) continue;
            verify(name, newId, r.replacement);
            t.removeFile(newId);
        }
    }

public:
    Replacement(Transport& transport, const Request& request)
        : t(transport), r(request), parent(resolve(t, r)), target(r.folder + L".kmz"),
          stage(L"transfer-" + uniqueSuffix()), ready(L"ready-" + uniqueSuffix()),
          backup(proofName(r)) {}

    bool run() {
        try {
            require(!r.expected.empty() && !r.replacement.empty());
            const auto old = lookup(target);
            const auto proof = lookup(backup);
            require(old.has_value() == !r.repair && proof.has_value() == r.repair);
            if (old) originalId = old->id;
            if (proof) proofId = proof->id;
            checkOriginal();
            require(!lookup(stage) && !lookup(ready));
        } catch (const Failure&) {
            throw Unchanged{};
        }
        try {
            newId = t.upload(parent, stage, r.replacement);
            require(!newId.empty() && newId != originalId && newId != proofId);
            // Exercise the actual filename property on a disposable object
            // before trying to rename the only copy of the saved flight.
            move(stage, ready, newId, r.replacement);
            require(resolve(t, r) == parent);
            if (!r.repair) move(target, backup, originalId, r.expected);
            else checkOriginal();
            move(ready, target, newId, r.replacement);
            require(resolve(t, r) == parent);
            verify(target, newId, r.replacement);
            const auto& displaced = r.repair ? proofId : originalId;
            verify(backup, displaced, r.expected);
            const auto files = t.children(parent);
            const auto saved = find(files, target, Kind::file);
            const auto previous = find(files, backup, Kind::file);
            require(saved && saved->id == newId && previous && previous->id == displaced);
        } catch (...) {
            if (!attempted) {
                // A failed stage (including a last-minute edit to the saved
                // flight) never authorizes a second write to the target.
                if (!newId.empty() && newId != originalId && newId != proofId) {
                    try { rollback(); } catch (...) {}
                }
                throw Unchanged{};
            }
            rollback();
            throw;
        }
        // Never reverse a verified commit on an uncertain cleanup error.
        try {
            t.removeFile(r.repair ? proofId : originalId);
            require(!lookup(backup));
        } catch (...) { return false; }
        return true;
    }
};
} // namespace odp
