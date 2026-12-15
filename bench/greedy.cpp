// Offline, single-sequence greedy decoder. Pin the llama.cpp revision in the study guide.
#include <llama.h>
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <iomanip>
#include <string>
#include <vector>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    llama_backend_init();
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    auto *m = llama_model_load_from_file(argv[1], mp);
    if (!m) return 3;
    auto cp = llama_context_default_params();
    cp.n_ctx = cp.n_batch = 2048;
    cp.n_threads = cp.n_threads_batch = 4;
    auto *ctx = llama_init_from_model(m, cp);
    if (!ctx) return 4;
    auto *vocab = llama_model_get_vocab(m);
    auto *sampler = llama_sampler_init_greedy();
    auto *batch = llama_batch_ext_init(ctx);
    std::vector<llama_token> cached;
    int bytes, cap;
    while (std::cin >> bytes >> cap) {
        if (bytes <= 0 || bytes > 32768 || cap <= 0 || cap > 256) return 5;
        std::cin.get();
        std::string prompt(bytes, ' ');
        if (!std::cin.read(prompt.data(), bytes)) return 6;
        std::vector<llama_token> tokens(2048);
        int n = llama_tokenize(vocab, prompt.data(), bytes, tokens.data(), 2048, true, true);
        if (n <= 0 || n + cap > 2048) return 7;
        tokens.resize(n);
        int keep = 0;
        while (keep + 1 < n && keep < (int)cached.size() && cached[keep] == tokens[keep]) ++keep;
        if (!llama_memory_seq_rm(llama_get_memory(ctx), 0, keep, -1)) return 8;
        int pos = keep, count = 0;
        std::string out;
        for (; count < cap;) {
            llama_batch_ext_clear(batch);
            for (int at = pos; at < (int)tokens.size(); ++at) {
                auto id = llama_batch_ext_add_token(batch, 0, tokens[at]);
                llama_batch_ext_set_pos(batch, id, &at);
                if (at + 1 == (int)tokens.size()) llama_batch_ext_set_output_logits(batch, id, true);
            }
            if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch)) return 9;
            pos = (int)tokens.size();
            if (cap == 1) {
                // Return the eight restricted next-token logits before sampling.
                auto *logits = llama_get_logits_ith(ctx, -1);
                std::ostringstream row;
                row << std::setprecision(9) << "[";
                for (char c = 'A'; c <= 'H'; ++c) {
                    llama_token id;
                    if (llama_tokenize(vocab, &c, 1, &id, 1, false, false) != 1) return 11;
                    if (c != 'A') row << ",";
                    row << logits[id];
                }
                row << "]";
                out = row.str();
                count = 1;
                break;
            }
            auto t = llama_sampler_sample(sampler, ctx, -1);
            ++count;
            if (llama_vocab_is_eog(vocab, t)) break;
            char buf[1024];
            int k = llama_token_to_piece(vocab, t, buf, sizeof buf, 0, false);
            if (k < 0) return 10;
            out.append(buf, k);
            tokens.push_back(t);
            if (cap == 40 && out.find('\n') != std::string::npos) break;
        }
        tokens.resize(pos);
        cached.swap(tokens);
        std::cout << n << " " << keep << " " << count << " " << out.size() << "\n" << out << std::flush;
    }
    llama_batch_ext_free(batch);
    llama_sampler_free(sampler);
    llama_free(ctx);
    llama_model_free(m);
    llama_backend_free();
}
