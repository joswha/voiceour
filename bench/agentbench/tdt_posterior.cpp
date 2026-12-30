// Offline training only. Each cell has log probabilities for blank, the next label and durations 0..4.
// A label can stay on its frame. Only a final blank can reach the end, and must reach it exactly.
#include <algorithm>
#include <cmath>
#include <limits>
#include <new>
#include <vector>

namespace {
constexpr double missing = -std::numeric_limits<double>::infinity();

void add(double &sum, double x) {
    if (x == missing) return;
    if (sum < x) std::swap(sum, x);
    if (x != missing) sum += std::log1p(std::exp(x - sum));
}
}  // namespace

// Returns log P(target | sound). Each output is the expected use of one input log probability.
extern "C" double tdt_posterior(const float *cells, int frames, int labels, float *counts) try {
    const int width = labels + 1, end = frames * width;
    std::vector<double> ahead(end, missing), behind(end + 1, missing);
    auto arcs = [&](int t, int j, auto &&visit) {
        const float *row = cells + 7 * (t * width + j);
        for (int d = 1; d <= 4; ++d) {
            const double weight = static_cast<double>(row[0]) + row[2 + d];
            if (t + d < frames) visit(0, d, (t + d) * width + j, weight);
            else if (t + d == frames && j + 1 == width) visit(0, d, end, weight);
        }
        if (j + 1 < width) {
            for (int d = 0; d <= 4 && t + d < frames; ++d)
                visit(1, d, (t + d) * width + j + 1, static_cast<double>(row[1]) + row[2 + d]);
        }
    };
    double total = missing;
    ahead[0] = 0.;
    for (int t = 0; t < frames; ++t) {
        for (int j = 0; j < width; ++j) {
            const double start = ahead[t * width + j];
            if (start == missing) continue;
            arcs(t, j, [&](int, int, int to, double weight) { add(to == end ? total : ahead[to], start + weight); });
        }
    }
    if (!std::isfinite(total)) return total;
    behind[end] = 0.;
    for (int t = frames - 1; t >= 0; --t) {
        for (int j = width - 1; j >= 0; --j) {
            const int at = t * width + j;
            double use[7] = {};
            arcs(t, j, [&](int label, int d, int to, double weight) {
                const double rest = weight + behind[to];
                add(behind[at], rest);
                const double probability = std::exp(ahead[at] + rest - total);
                use[label] += probability;
                use[2 + d] += probability;
            });
            std::copy(use, use + 7, counts + 7 * at);
        }
    }
    return total;
} catch (const std::bad_alloc &) {
    return std::numeric_limits<double>::quiet_NaN();
}
