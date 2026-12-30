// stream.h: the loop of Pair::read (pinned-11, pair.cpp) in steps, so that a piece can be read before the recording ends.
//
// Of the whole length a cut knows only pair::range(rest, most) = {most / 2, min(most, rest - most / 4)}. For every rest from
// most + most / 4 on that is {most / 2, most}, and the cut looks at no sample behind `most`. So once that much has arrived, neither the
// cut nor the piece before it can change any more, however long the recording gets.
#pragma once

#include "cuts.h"

#include <string>

namespace stream {

using Ends = std::vector<std::pair<size_t, size_t>>;

// `Source` has ends(pcm, most), the sentence ends in the first `most` samples, and choose(pcm, samples, piece), the reading of one piece.
// `Reading` is Pair's.
template <class Reading, class Source>
struct Stream {
    Source &source;
    size_t most, pause;  // samples; most 0: never cut
    Reading out{};
    size_t start = 0;    // of the next piece

    bool certain(size_t arrived) const { return most && arrived - start >= most + most / 4; }

    // The next piece of a recording that has `size` samples, or at least so many if the piece is certain.
    void piece(const float *pcm, size_t size) {
        const size_t rest = size - start;
        const bool last = !most || rest <= most;
        pair::Cut end{rest, true};
        if (!last) {
            const Ends ends = source.ends(pcm + start, most);
            const auto [from, to] = pair::range(rest, most);
            end = pair::cut(pcm + start, from, to, pause, ends);
        }
        Reading one;
        source.choose(pcm + start, end.at, one);
        const auto join = [](std::string &to, const std::string &text) { if (!text.empty()) to += (to.empty() ? "" : " ") + text; };
        join(out.first, one.first), join(out.second, one.second), join(out.spoken, one.spoken), out.alone |= one.alone, start += end.at;
        if (!last) out.joins.push_back({start, out.spoken.size(), end.sentence});
    }
};

}  // namespace stream
