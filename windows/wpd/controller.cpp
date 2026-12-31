#include "portable.h"
#include <fcntl.h>
#include <io.h>
#include <iostream>
#include <memory>
#include <sstream>

static_assert(sizeof(void*) == 8, "Windows x64 is required");

namespace odp {
Text fromUtf8(const Bytes& bytes) {
    require(!bytes.empty() && bytes.size() <= identityLimit && bytes.find('\0') == Bytes::npos);
    const int n = static_cast<int>(bytes.size());
    Text s(bytes.size(), L'\0');
    const int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, bytes.data(), n, s.data(), n);
    require(count > 0);
    s.resize(count);
    return s;
}

Bytes utf8(const Text& s) {
    require(!s.empty() && s.size() <= identityLimit);
    const int n = static_cast<int>(s.size());
    Bytes result(s.size() * 4, '\0');
    const int count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, s.data(), n,
                                          result.data(), n * 4, nullptr, nullptr);
    require(count > 0 && count <= identityLimit);
    result.resize(count);
    return result;
}

Bytes quote(const Text& s) {
    Bytes result = "\"";
    constexpr char hex[] = "0123456789abcdef";
    for (unsigned char c : utf8(s)) {
        if (c < 32) {
            result += "\\u00";
            result += hex[c >> 4];
            result += hex[c & 15];
        } else {
            if (c == '"' || c == '\\') result += '\\';
            result += static_cast<char>(c);
        }
    }
    return result + '"';
}

Bytes listing(Transport& t, const Text& model) {
    Bytes json = "[";
    const auto serial = t.serial();
    const auto scan = discover(t);
    if (!scan.storage) return R"({"empty":"no-storage"})";
    if (!scan.folder) return R"({"empty":"no-folder"})";
    if (scan.slots.empty()) return R"({"empty":"no-flight"})";
    for (const auto& slot : scan.slots) {
        if (json.size() > 1) json += ',';
        json += "{\"device\":" + quote(model) + ",\"serial\":" + quote(serial) +
                ",\"storage\":" + quote(slot.storage) + ",\"storage_id\":" + quote(slot.persistent) +
                ",\"folder\":" + quote(slot.folder) + "}";
    }
    return json + "]";
}

Bytes field(std::istream& in, size_t maxBytes) {
    // Windows x64 uses little-endian uint32_t on the wire.
    uint32_t count = 0;
    require(in.read(reinterpret_cast<char*>(&count), sizeof(count)).good() && count <= maxBytes);
    Bytes value(count, '\0');
    require(in.read(value.data(), count).good());
    return value;
}

Request parse(std::istream& in, const Text& mode) {
    Request r;
    r.serial = fromUtf8(field(in, identityLimit));
    r.storage = fromUtf8(field(in, identityLimit));
    checkIdentity(r.serial);
    checkIdentity(r.storage);
    r.folder = fromUtf8(field(in, 36));
    require(uuid(r.folder));
    const bool reading = mode == L"read" || mode == L"proof";
    r.expected = field(in, reading ? 0 : limit);
    r.replacement = field(in, reading ? 0 : limit);
    if (mode != L"read") {
        r.transaction = fromUtf8(field(in, 36));
        require(uuid(r.transaction));
    }
    require(in.peek() == std::istream::traits_type::eof() && in.eof() && !in.bad());
    if (!reading) require(!r.replacement.empty() && !r.expected.empty());
    r.repair = mode == L"repair";
    return r;
}

// Opening for write can fail even after a successful read. A refusal during
// connection or path resolution cannot have changed the saved flight. Once
// run() begins, only Replacement can establish that the target was untouched.
template<class Connect>
Bytes writeFlight(const Request& request, Connect connect) {
    bool started = false;
    try {
        auto device = connect();
        Replacement operation(*device, request);
        started = true;
        return operation.run() ? "OK" : "CLEANUP";
    } catch (const Failure&) {
        if (!started) throw Unchanged{};
        throw;
    }
}

Bytes execute(const Text& mode) {
    require(mode == L"discover" || mode == L"read" || mode == L"proof" ||
            mode == L"replace" || mode == L"recover" || mode == L"repair");
    if (mode != L"discover") require(_setmode(_fileno(stdin), _O_BINARY) != -1);
    const Request r = mode == L"discover" ? Request{} : parse(std::cin, mode);
    Apartment apartment;
    if (mode == L"replace" || mode == L"recover" || mode == L"repair") {
        return writeFlight(r, [] {
            const auto pnp = connectedDevice();
            require(!pnp.empty());
            return std::make_unique<Portable>(pnp, true);
        });
    }
    const auto pnp = connectedDevice();
    if (pnp.empty() && mode == L"discover") return R"({"empty":"no-device"})";
    require(!pnp.empty());
    Portable t(pnp, false);
    if (mode == L"discover") return listing(t, t.model());
    if (mode == L"read") return read(t, r);
    return readProof(t, r);
}
} // namespace odp

#include "synthetic.h"

int wmain(int argc, wchar_t** argv) {
    try {
        odp::require(argc == 2 && _setmode(_fileno(stdout), _O_BINARY) != -1);
        const odp::Text mode(argv[1]);
        odp::Bytes output;
        if (mode == L"self-test") {
            odp::selfTest();
            output = "PASS";
        } else if (mode == L"test-frame") {
            // Exercise the Python adapter and compiled parser together. This
            // branch cannot construct a Portable or call connectedDevice().
            odp::require(_setmode(_fileno(stdin), _O_BINARY) != -1);
            odp::Synthetic t;
            const auto r = odp::parse(std::cin, L"replace");
            odp::require(r.replacement == t.request.replacement && r.transaction == t.request.transaction);
            odp::require(odp::Replacement(t, r).run() && odp::read(t, r) == r.replacement);
            output = odp::listing(t, L"DJI synthetic");
        } else {
            output = odp::execute(mode);
        }
        odp::require(std::cout.write(output.data(), output.size()).flush().good());
        return 0;
    } catch (const odp::Unchanged&) {
        return 4;
    } catch (const odp::Missing&) {
        if (argc != 2 || wcscmp(argv[1], L"read") != 0) return 1;
        std::cerr << "The saved KMZ is missing from the matched folder.\n";
        return 3;
    } catch (...) {
        std::cerr << "Controller request could not be verified. Keep any local backup.\n";
        return 1;
    }
}
