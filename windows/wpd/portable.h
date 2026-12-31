#pragma once

#include "mission.h"
#include <portabledeviceapi.h>
#include <portabledevice.h>
#include <wrl/client.h>

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "PortableDeviceGuids.lib")

namespace odp {
using Microsoft::WRL::ComPtr;
using Values = ComPtr<IPortableDeviceValues>;

inline void ok(HRESULT hr) { require(hr == S_OK); }

// SetValues can return access denied for the request or for just the
// filename property. A disconnect or an unspecified failure is uncertain.
inline void checkRename(HRESULT request, HRESULT filename = S_OK) {
    const auto denied = [](HRESULT hr) {
        return hr == E_ACCESSDENIED || hr == HRESULT_FROM_WIN32(ERROR_WRITE_PROTECT);
    };
    if (denied(request) || (SUCCEEDED(request) && denied(filename))) throw RenameDenied{};
    ok(request);
    ok(filename);
}

template<class T> ComPtr<T> create(REFCLSID cls) {
    ComPtr<T> p;
    ok(CoCreateInstance(cls, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&p)));
    return p;
}

struct Apartment {
    Apartment() { require(SUCCEEDED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))); }
    ~Apartment() { CoUninitialize(); }
};

struct ComText {
    LPWSTR p = nullptr;
    ~ComText() { CoTaskMemFree(p); }
    Text value() const {
        if (!p || !*p) throw Failure{};
        return p;
    }
};

inline Text stringValue(const Values& values, REFPROPERTYKEY key) {
    ComText text;
    ok(values->GetStringValue(key, &text.p));
    return text.value();
}

inline GUID guidValue(const Values& values, REFPROPERTYKEY key) {
    GUID value{};
    ok(values->GetGuidValue(key, &value));
    return value;
}

inline bool usbCandidate(const Text& pnp) {
    // Filter before Open. Do not probe phones, network devices or even
    // arbitrary devices with a user-editable friendly name starting in DJI.
    const Text prefix = LR"(\\?\usb#vid_2ca3&pid_)";
    return sameIgnoringCase(pnp.substr(0, prefix.size()), prefix);
}

inline bool branded(const Text& manufacturer) {
    const auto offset = sameIgnoringCase(manufacturer.substr(0, 3), L"SZ ") ? 3u : 0u;
    const auto end = offset + 3;
    return sameIgnoringCase(manufacturer.substr(offset, 3), L"DJI") &&
           (manufacturer.size() == end || iswspace(manufacturer[end]) || manufacturer[end] == L'-');
}

inline Text oneDevice(const std::vector<Text>& candidates) {
    require(candidates.size() <= 1);
    return candidates.empty() ? Text{} : candidates.front();
}

inline Text connectedDevice() {
    auto manager = create<IPortableDeviceManager>(CLSID_PortableDeviceManager);
    ok(manager->RefreshDeviceList());
    DWORD count = 0;
    ok(manager->GetDevices(nullptr, &count));
    if (!count) return {};
    struct List : std::vector<LPWSTR> {
        using std::vector<LPWSTR>::vector;
        ~List() { for (auto p : *this) CoTaskMemFree(p); }
    } ids(count, nullptr);
    ok(manager->GetDevices(ids.data(), &count));
    require(count == ids.size());
    std::vector<Text> candidates;
    for (auto id : ids) {
        if (!id || !*id) throw Failure{};
        if (!usbCandidate(id)) continue;
        wchar_t maker[512]{};
        DWORD length = ARRAYSIZE(maker);
        ok(manager->GetDeviceManufacturer(id, maker, &length));
        if (branded(maker)) candidates.emplace_back(id);
    }
    return oneDevice(candidates);
}

class Portable final : public Transport {
    ComPtr<IPortableDevice> device;
    ComPtr<IPortableDeviceContent> content;
    ComPtr<IPortableDeviceProperties> properties;
    ComPtr<IPortableDeviceResources> resources;

    Values values(const Text& id, std::initializer_list<PROPERTYKEY> fields) {
        auto keys = create<IPortableDeviceKeyCollection>(CLSID_PortableDeviceKeyCollection);
        for (const auto& field : fields) ok(keys->Add(field));
        Values result;
        // WPD may return S_FALSE for keys inapplicable to this object type.
        // Each applicable key is required separately below.
        require(SUCCEEDED(properties->GetValues(id.c_str(), keys.Get(), &result)) && result);
        return result;
    }

    Object describe(const Text& id, const Text& parent) {
        const auto v = values(id, {WPD_OBJECT_PARENT_ID, WPD_OBJECT_CONTENT_TYPE,
            WPD_FUNCTIONAL_OBJECT_CATEGORY, WPD_OBJECT_NAME, WPD_OBJECT_ORIGINAL_FILE_NAME,
            WPD_OBJECT_SIZE, WPD_OBJECT_PERSISTENT_UNIQUE_ID});
        require(stringValue(v, WPD_OBJECT_PARENT_ID) == parent);
        const GUID type = guidValue(v, WPD_OBJECT_CONTENT_TYPE);
        if (parent == root) {
            if (type == WPD_CONTENT_TYPE_FUNCTIONAL_OBJECT &&
                guidValue(v, WPD_FUNCTIONAL_OBJECT_CATEGORY) == WPD_FUNCTIONAL_CATEGORY_STORAGE) {
                return {id, stringValue(v, WPD_OBJECT_NAME), Kind::storage,
                        stringValue(v, WPD_OBJECT_PERSISTENT_UNIQUE_ID)};
            }
            return {id, {}, Kind::other, {}};
        }
        const auto name = stringValue(v, WPD_OBJECT_ORIGINAL_FILE_NAME);
        if (type == WPD_CONTENT_TYPE_FOLDER) return {id, name, Kind::folder, {}};
        if (type == WPD_CONTENT_TYPE_GENERIC_FILE || type == WPD_CONTENT_TYPE_UNSPECIFIED ||
            type == WPD_CONTENT_TYPE_DOCUMENT) {
            ULONGLONG size = 0;
            ok(v->GetUnsignedLargeIntegerValue(WPD_OBJECT_SIZE, &size));
            return {id, name, Kind::file, {}, size};
        }
        return {id, name, Kind::other, {}};
    }

public:
    Portable(const Text& pnp, bool writing) {
        auto client = create<IPortableDeviceValues>(CLSID_PortableDeviceValues);
        ok(client->SetStringValue(WPD_CLIENT_NAME, L"OpenDronePlanner"));
        ok(client->SetUnsignedIntegerValue(WPD_CLIENT_SECURITY_QUALITY_OF_SERVICE, SECURITY_IDENTIFICATION));
        ok(client->SetUnsignedIntegerValue(WPD_CLIENT_DESIRED_ACCESS,
                                          writing ? GENERIC_READ | GENERIC_WRITE : GENERIC_READ));
        device = create<IPortableDevice>(CLSID_PortableDeviceFTM);
        ok(device->Open(pnp.c_str(), client.Get()));
        ok(device->Content(&content));
        ok(content->Properties(&properties));
        ok(content->Transfer(&resources));
    }

    ~Portable() override { device->Close(); }

    Text serial() override {
        const auto v = values(root, {WPD_DEVICE_MANUFACTURER, WPD_DEVICE_SERIAL_NUMBER, WPD_DEVICE_TRANSPORT});
        DWORD transport = 0;
        ok(v->GetUnsignedIntegerValue(WPD_DEVICE_TRANSPORT, &transport));
        require(transport == WPD_DEVICE_TRANSPORT_USB && branded(stringValue(v, WPD_DEVICE_MANUFACTURER)));
        auto id = stringValue(v, WPD_DEVICE_SERIAL_NUMBER);
        checkIdentity(id);
        return id;
    }

    Text model() {
        return stringValue(values(root, {WPD_DEVICE_MODEL}), WPD_DEVICE_MODEL);
    }

    Objects children(const Text& parent) override {
        ComPtr<IEnumPortableDeviceObjectIDs> objects;
        ok(content->EnumObjects(0, parent.c_str(), nullptr, &objects));
        Objects result;
        std::set<Text> seen{parent, root};
        for (;;) {
            ComText object;
            ULONG fetched = 0;
            const HRESULT status = objects->Next(1, &object.p, &fetched);
            if (status == S_FALSE && fetched == 0) break;
            require(status == S_OK && fetched == 1);
            const auto id = object.value();
            require(seen.insert(id).second);
            result.push_back(describe(id, parent));
        }
        return result;
    }

    Bytes download(const Object& file) override {
        require(file.size && file.size <= limit);
        ComPtr<IStream> stream;
        DWORD suggested = 0;
        ok(resources->GetStream(file.id.c_str(), WPD_RESOURCE_DEFAULT, STGM_READ, &suggested, &stream));
        Bytes bytes;
        bytes.reserve(static_cast<size_t>(file.size));
        const DWORD chunk = suggested ? std::min(suggested, 65536UL) : 65536;
        std::vector<char> buffer(chunk);
        for (;;) {
            ULONG count = 0;
            const HRESULT hr = stream->Read(buffer.data(), chunk, &count);
            if ((hr != S_OK && hr != S_FALSE) || count > chunk || bytes.size() + count > file.size)
                throw Failure{};
            bytes.append(buffer.data(), count);
            if (!count || hr == S_FALSE) break;
        }
        require(bytes.size() == file.size);
        return bytes;
    }

    Text upload(const Text& parent, const Text& name, const Bytes& bytes) override {
        require(!bytes.empty() && bytes.size() <= limit);
        auto v = create<IPortableDeviceValues>(CLSID_PortableDeviceValues);
        ok(v->SetStringValue(WPD_OBJECT_PARENT_ID, parent.c_str()));
        ok(v->SetStringValue(WPD_OBJECT_ORIGINAL_FILE_NAME, name.c_str()));
        ok(v->SetStringValue(WPD_OBJECT_NAME, name.c_str()));
        ok(v->SetGuidValue(WPD_OBJECT_CONTENT_TYPE, WPD_CONTENT_TYPE_GENERIC_FILE));
        ok(v->SetGuidValue(WPD_OBJECT_FORMAT, WPD_OBJECT_FORMAT_UNSPECIFIED));
        ok(v->SetUnsignedLargeIntegerValue(WPD_OBJECT_SIZE, bytes.size()));
        ComPtr<IStream> stream;
        DWORD suggested = 0;
        ok(content->CreateObjectWithPropertiesAndData(v.Get(), &stream, &suggested, nullptr));
        ComPtr<IPortableDeviceDataStream> data;
        try {
            ok(stream.As(&data));
            const size_t chunk = suggested ? std::min(suggested, 65536UL) : 65536;
            for (size_t offset = 0; offset < bytes.size();) {
                const auto count = static_cast<ULONG>(std::min(bytes.size() - offset, chunk));
                ULONG sent = 0;
                ok(stream->Write(bytes.data() + offset, count, &sent));
                require(sent && sent <= count);
                offset += sent;
            }
            ok(stream->Commit(STGC_DEFAULT));
        } catch (...) {
            stream->Revert();
            throw;
        }
        ComText id;
        ok(data->GetObjectID(&id.p));
        return id.value();
    }

    void renameFile(const Text& id, const Text& name) override {
        auto v = create<IPortableDeviceValues>(CLSID_PortableDeviceValues);
        ok(v->SetStringValue(WPD_OBJECT_ORIGINAL_FILE_NAME, name.c_str()));
        Values result;
        const HRESULT hr = properties->SetValues(id.c_str(), v.Get(), &result);
        HRESULT filename = S_OK;
        if (SUCCEEDED(hr) && result) {
            HRESULT value = S_OK;
            if (result->GetErrorValue(WPD_OBJECT_ORIGINAL_FILE_NAME, &value) == S_OK)
                filename = value;
        }
        checkRename(hr, filename);
        // SetValues can succeed without changing the actual filename.
        // Replacement::move enumerates and reads the same ID at the new name.
    }

    void removeFile(const Text& id) override {
        auto ids = create<IPortableDevicePropVariantCollection>(CLSID_PortableDevicePropVariantCollection);
        PROPVARIANT value{};
        value.vt = VT_LPWSTR;
        value.pwszVal = const_cast<LPWSTR>(id.c_str()); // Add copies the borrowed string.
        ok(ids->Add(&value));
        ok(content->Delete(PORTABLE_DEVICE_DELETE_NO_RECURSION, ids.Get(), nullptr));
    }
};
} // namespace odp
