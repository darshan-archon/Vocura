---
title: Speech providers
tags:
  - vocura/service
---

# Speech providers

Recognition turns caller audio into text. Synthesis turns the reply from the [[Reception API]] back into audio. The [[Voice worker]] selects its speech path from configuration.

The repository describes local recognition with Piper playback, hybrid Sarvam recognition with local recovery and Piper, and streaming Sarvam recognition and synthesis. Hindi and mixed-language settings matter when comparing results. The lab records its own Hindi decoder choice.

For evidence on quiet speech, overlap and the delay between speech ending and a final transcript, see [[Evaluation]].

## Sources

- [services/voice/providers.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/providers.py)
- [services/voice/local_speech.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/local_speech.py)
- [services/voice/engine/speech_router.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/engine/speech_router.py)
- [docs/HINGLISH.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/HINGLISH.md)
- [docs/v2s/evidence/M8-2.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/v2s/evidence/M8-2.md)
