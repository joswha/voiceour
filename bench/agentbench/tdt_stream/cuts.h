// cuts.h: where a long recording is cut into pieces that are read one by one. The transducer attends to the whole recording, so its
// memory grows with the square of the length.
#pragma once

#include <cstddef>
#include <utility>
#include <vector>

namespace pair {

constexpr size_t RATE = 16000;

// The range for the first cut of a recording that still has `rest` samples, more than `most`: from half of `most` to `most`, but the
// last piece keeps at least a quarter of `most`.
std::pair<size_t, size_t> range(size_t rest, size_t most);

struct Quiet { size_t middle = 0; double power = 0; };  // `power`: the mean square without a constant offset

// The quietest `pause` samples between two places, looked for in steps of 10 ms. The places are at least `pause` apart.
Quiet quietest(const float *pcm, size_t from, size_t to, size_t pause);

// The best cut of a range: the quietest pause at one of the `ends`, which are the stretches between the last word of a sentence and
// the next word. An end counts only if its pause is nearer to the quietest one of the range than to the range's mean, both in
// decibels. Without one the quietest pause of the range decides.
struct Cut { size_t at; bool sentence; };
Cut cut(const float *pcm, size_t from, size_t to, size_t pause, const std::vector<std::pair<size_t, size_t>> &ends);

}  // namespace pair
