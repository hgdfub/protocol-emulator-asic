# How the off-list protocol was chosen

After the RTL freeze, one protocol had to be chosen by someone who had never seen this repository, so that we could not
pick one our hardware happened to suit. We gave a fixed prompt, written and frozen before the freeze, once to a
freshly started language model that had no tools and no access to the repository: Claude Opus 5.5, the model family
the project was carried out with, in a new session that saw nothing but the prompt. Its first answer was used.

- `offlist-prompt.txt`: the prompt exactly as given (sha256 `485e77f3aec1bec0d12fbf3d3bc2274c7ba98603d8cf6cf8ed08e0fea64dc737`,
  the digest frozen with the prompt before the run).
- `offlist-answer.txt`: the answer exactly as returned (sha256
  `75d794c56c5d76bfbfb26b24e9c8e9a1c837b06d37358ae342351f47ba93a787`); only the run's metadata is left out.

The answer lists seven options. The frozen rule takes the first option that meets all six feasibility conditions,
checked against the specification each option cites. Option 1 (SD card native bus) fails the timing condition: the SD
specification requires the card's output to change within 50 ns (identification mode) and 14 ns (transfer mode) of the
clock edge, faster than the chip can react. Option 2, SSI (absolute-encoder interface, chip as the encoder, 500 kHz
master clock), meets all six and became the off-list protocol.
