// An early cut must not consume the last 22.5 seconds, even if a sentence ends just before 90 seconds.
#include "../agentbench/tdt_stream/stream.h"

#include <cassert>
#include <cmath>
#include <limits>

namespace {
constexpr size_t rate = pair::RATE, most = 90 * rate, pause = rate * 3 / 10;
constexpr size_t certain = most + most / 4;

struct Reading {
    struct Join { size_t at, bytes; bool sentence; };
    std::vector<Join> joins;
    std::string first, second, spoken;
    bool alone = false;
};

struct Source {
    std::vector<size_t> lengths;
    stream::Ends ends(const float *pcm, size_t count) const {
        assert(count == most && std::isfinite(pcm[count - 1]));
        return {{45 * rate, 46 * rate}, {89 * rate, most}};
    }
    void choose(const float *pcm, size_t count, Reading &out) {
        assert(count && count <= most && std::isfinite(pcm[count - 1]));
        lengths.push_back(count);
        out.spoken = std::to_string(count);
        out.alone = true;
    }
};
}  // namespace

int main() {
    // The later pause is silent. The earlier one has the same power as ordinary speech.
    std::vector<float> audio(2 * certain, std::numeric_limits<float>::quiet_NaN());
    for (size_t i = 0; i < certain; i++) audio[i] = i >= 89 * rate && i < most ? 0.f : (i % 2 ? .5f : -.5f);
    Source source;
    stream::Stream<Reading, Source> early{source, most, pause};
    assert(!early.certain(certain - 1) && early.certain(certain));
    early.piece(audio.data(), certain);
    const size_t cut = 89 * rate + pause / 2;
    assert(early.start == cut && early.out.joins.front().sentence);
    assert(!early.certain(cut + certain - 1) && early.certain(cut + certain));
    for (size_t i = certain; i < audio.size(); i++) audio[i] = i % 2 ? .25f : -.25f;
    while (early.certain(audio.size())) early.piece(audio.data(), audio.size());
    while (early.start < audio.size()) early.piece(audio.data(), audio.size());
    assert(source.lengths.back() >= most / 4);
    Source offline;
    stream::Stream<Reading, Source> whole{offline, most, pause};
    while (whole.start < audio.size()) whole.piece(audio.data(), audio.size());
    assert(offline.lengths == source.lengths && early.out.spoken == whole.out.spoken);

    Source shortSource;
    stream::Stream<Reading, Source> shortRun{shortSource, most, pause};
    const size_t stop = most + 1;
    assert(!shortRun.certain(stop));
    while (shortRun.start < stop) shortRun.piece(audio.data(), stop);
    assert(shortSource.lengths.size() == 2 && shortSource.lengths[0] != cut);
    assert(shortSource.lengths.back() >= most / 4);
}
