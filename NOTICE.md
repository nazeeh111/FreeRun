# Provenance

FreeRun is distributed under the [MIT license](LICENSE). The implementation,
synthetic programs, study tables and examples are part of this project.

The comparison downloads no dependencies at run time. To exercise the upstream
loop, provide a checkout of [Microsoft FreeHand](https://github.com/microsoft/FreeHand/tree/a5e3ebefb17393649549ff855551e4fd74bccadc),
used under its MIT license. The small local decoder uses the public headers
and libraries of [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/aa16847d7c49c1094d076dc8e1cdd2413b485a98).
Neither upstream source tree is bundled.

The Qwen readout archive contains scores and measurements for the project's
public grammar. No Qwen weights or inference libraries are included.
Obtain [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B) separately under its
own terms for fresh direct inference. The study used [the quantized GGUF](https://ollama.com/library/qwen3:0.6b/blobs/7f4030143c1c)
identified by SHA-256 in the model manifest. Other formats or builds
may give different scores.

The lexical model files are small parameter tables fit from the included
grammar by this project's training code. Published traces contain only
synthetic task inputs and public outputs. The result of a self-check is always
distinguished from a private grade.
