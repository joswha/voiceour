// Offline research only. Mirror beam.search's traversal, including the arrival order of ties.
// A node identifies an entire collapsed prefix. Two prefixes may share a scorer state but must
// never share their alignment masses. Only the current and next frontiers carry those masses.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <new>
#include <vector>

namespace {
using Step = int (*)(int state, int token, double *gain);
constexpr double missing = -std::numeric_limits<double>::infinity();
constexpr int failure = -1, exhausted = -2;

struct Node {
    int parent, token, state;
    double score;
    int child = -1, sibling = -1, frame = -1, slot = 0;
};

struct Item {
    int node, order;
    double blank = 0, label = 0, rank = missing;
    double mass() const { return blank + label; }
};

struct Move {
    uint64_t key = 0;
    double gain = 0;
    int state = 0;
};

class Search {
    Step step;
    std::vector<Move> moves;
    std::vector<Node> nodes;
    std::vector<Item> current, next;

    // Python interns the scorer states. A collision replaces a cached move; it cannot change
    // the answer. Token -1 means the end of the sequence, not the CTC blank.
    int advance(int state, int token, double &gain) {
        if (!step) {
            gain = 0;
            return 0;
        }
        uint64_t key = (uint64_t(state) << 32) | unsigned(token + 2);
        auto hash = (2654435761U * state) ^ (40503U * (token + 2));
        Move &move = moves[hash & (moves.size() - 1)];
        if (move.key != key) {
            move.state = step(state, token, &move.gain);
            move.key = key;
        }
        gain = move.gain;
        return move.state;
    }

    int extend(int parent, int token) {
        for (int i = nodes[parent].child; i >= 0; i = nodes[i].sibling) {
            if (nodes[i].token == token) return i;
        }
        double gain;
        int state = advance(nodes[parent].state, token, gain);
        if (state < 0) return failure;
        int i = int(nodes.size());
        nodes.push_back({parent, token, state, nodes[parent].score + gain, -1, nodes[parent].child});
        nodes[parent].child = i;
        return i;
    }

    Item &reach(int frame, int id) {
        Node &node = nodes[id];
        if (node.frame != frame) {
            node.frame = frame;
            node.slot = int(next.size());
            next.push_back({id, node.slot});
        }
        return next[node.slot];
    }

    bool prune(int width) {
        if (int(next.size()) > width) {
            for (auto &item : next) {
                if (item.mass()) item.rank = std::log(item.mass()) + nodes[item.node].score;
            }
            std::partial_sort(next.begin(), next.begin() + width, next.end(), [](const Item &a, const Item &b) {
                return a.rank != b.rank ? a.rank > b.rank : a.order < b.order;
            });
            next.resize(width);
        }
        double scale = 0;
        for (const auto &item : next) scale = std::max(scale, item.mass());
        if (!scale) return false;
        for (auto &item : next) {
            item.blank /= scale;
            item.label /= scale;
        }
        current.swap(next);
        return true;
    }

    int finish(uint16_t *output) {
        int best = -1;
        double high = missing;
        for (const auto &item : current) {
            const Node &node = nodes[item.node];
            double gain;
            if (advance(node.state, -1, gain) < 0) return failure;
            double value = item.mass() ? std::log(item.mass()) + (node.score + gain) : missing;
            if (best < 0 || value > high) {
                best = item.node;
                high = value;
            }
        }
        int length = 0;
        while (best) {
            output[length++] = uint16_t(nodes[best].token);
            best = nodes[best].parent;
        }
        std::reverse(output, output + length);
        return length;
    }

public:
    explicit Search(Step fn) : step(fn) {}

    int run(int frames, int columns, const uint16_t *ids, const double *prob, const uint8_t *offer,
            int width, int vocab, uint16_t *output) {
        if (step) moves.resize(frames < 128 ? 4096 : 16384);
        nodes.reserve(1 + std::min(frames * width, 65536));
        nodes.push_back({-1, -1, 0, 0.});
        current.push_back({0, 0, 1.});
        std::vector<double> table(vocab);
        std::vector<int> active;
        active.reserve(columns);
        for (int t = 0; t < frames; ++t, ids += columns, prob += columns, offer += columns) {
            active.clear();
            next.clear();
            for (int j = 0; j < columns; ++j) {
                table[ids[j]] = prob[j];
                if (ids[j] && offer[j] && prob[j]) active.push_back(j);
            }
            for (const auto &item : current) {
                int last = nodes[item.node].token;
                // Blanks and repeats still contribute below the extension floor.
                Item &kept = reach(t, item.node);
                kept.blank += item.mass() * table[0];
                if (item.label) kept.label += item.label * table[last];
                for (int j : active) {
                    double v = prob[j] * (last == ids[j] ? item.blank : item.mass());
                    if (!v) continue;
                    int child = extend(item.node, ids[j]);
                    if (child < 0) return failure;
                    reach(t, child).label += v;
                }
            }
            for (int j = 0; j < columns; ++j) table[ids[j]] = 0;
            if (!prune(width)) return -3 - t;
        }
        return finish(output);
    }
};
} // namespace

extern "C" int prefix_search(int frames, int columns, const uint16_t *ids, const double *prob,
                             const uint8_t *offer, int width, int vocab, Step step, uint16_t *output) {
    try {
        return Search(step).run(frames, columns, ids, prob, offer, width, vocab, output);
    } catch (const std::bad_alloc &) {
        return exhausted;
    }
}
