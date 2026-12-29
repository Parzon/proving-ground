# Proving ground

Proves that all the projects of a home server work together, by using them as their owner would.

**Status:** works, first version of 29 December 2026.

## What it does

Every project tests itself; nobody tests the whole. The proving ground speaks to the house with several voices, with noise in the room, listens to the answer, presses the buttons, breaks things in the middle, and then counts what is really on the disk.

```
85 of 89 work, 3 broken, 1 shaky.

  BROKEN  "Yes" and "No" alone are understood, from five voices in three kinds of noise  (never worked, first tried 29 Dec 12:14)
  BROKEN  "Stop", "More" and "Quiet" alone are understood  (never worked, first tried 29 Dec 12:15)
  BROKEN  While The Tutor waits for an answer, the server can still be asked by its name, and "stop" ends the lesson  (since 29 Dec 14:59, after orchestrator 2b9f03586e -> 9fe30e759f, the-tutor f7d3b95db1 -> a2292fdde6)
  SHAKY   The time comes at once, without a model  (failed once, then worked)

  works   a day: 16, talking: 22, broken parts: 20, link, files, clock: 14, new projects: 13

To repair
---------

tutor-lets-go (broken)
  step 2 (say 'Server, how hot is the graphics card?'): expected the agents ['server'], asked were ['tutor'], heard was 'Server how hot is the graphics card?'
  repeat: proving-ground run --only tutor-lets-go --at orchestrator=9fe30e759f --at flight-deck=a1d952a9dc --at the-tutor=a2292fdde6
  logs and files: /tmp/proving-ground-xgzilgfa
...

The machine had a load of 14 to 41 on 24 processors; times are to be read with that.
End of speech to first sound, agent chosen at once: 0.8 s; to the answer 1.0 s, slowest 22.7 s (93 requests)
End of speech to first sound, agent chosen by the model: 0.7 s; to the answer 2.7 s, slowest 6.8 s (6 requests)
```

That is the run of 29 December, 15:04. The first two lines were a mistake of the test: its computer voices say single words badly. Recordings of real people are understood (yes 60, no 59, stop 58 of 60, with the version before), and the scenarios use those now. The Tutor's fault was real and was repaired the same day. The first lines are for the owner, the rest for whoever repairs it: what was expected, what came, since when, after which commit, and the command that plays it again.

- **Real programs, invented house.** For each scenario the committed versions of the projects start on free ports, with invented notes, ideas, queues, meetings and lamps. A fence in the kernel keeps them away from the owner's files and from the live services ([why](docs/decisions/0001-a-fence-not-only-settings.md)).
- **Real devices, as far as a server has them.** The iPhone app runs in a real Chrome with a sound file as its microphone; the room device hears a scene from a file.
- **Real sound.** Requests are spoken, mixed with noise and sent as a phone sends them; every spoken answer is transcribed again and compared.
- **Broken on purpose.** Services are killed in the middle, the model's queue is full, connections are slow and drop, files are damaged, the clock goes over midnight. Afterwards nothing may be lost, doubled, or claimed as done when it is not.
- **Scenarios are text.** 111 of them in [scenarios/](scenarios/README.md).

## Run it

Needs Linux 6.12 or newer, git, ffmpeg, [uv](https://docs.astral.sh/uv/), the sibling projects in `~/projects`, a speech service ([cpu-voice](https://github.com/Parzon/cpu-voice)) and a language model on their usual ports. The clock tests need gcc.

```bash
git clone https://github.com/Parzon/proving-ground && cd proving-ground
./check
./proving-ground list
./proving-ground run --only talking                    # a group, or one scenario by its id
./proving-ground run --at orchestrator=feat/house      # another commit than main
./proving-ground run                                   # everything, about 15 minutes
```

A whole run is better a unit of its own, so that it survives the end of a login. Started again it goes on where it was cut off:

```bash
systemd-run --user --unit=proving-ground-run ~/projects/proving-ground/proving-ground run
```

**Every night:** `proving-ground night --note` only looks at the live services and writes one line to [Flight Recorder](https://github.com/Parzon/flight-recorder):

```
- 29 Dec 15:03 Night check: all 9 work.
```

**For the voice:** `proving-ground agent` tells how the last run went; the suggested entry is in [docs/agent.toml](docs/agent.toml).

Paths and ports are in `settings.toml` in `~/local-ai/private/proving-ground` (or `$PROVING_GROUND`); the names and defaults are in [settings.py](src/proving_ground/settings.py).

## How it is built

Python 3.12 and its standard library. See [docs/architecture.md](docs/architecture.md). Decisions that are hard to reverse are in [docs/decisions/](docs/decisions/).

## Limits

- Sentences are spoken by computer voices. They find what breaks between the programs, not how well one person is understood. Only single words come from real people.
- Those recordings are not in the repository: `tools/take_real_words.py` takes them from Speech Commands v0.02 (Google, CC BY 4.0).
- The house has no systemd, so switching services in the cockpit is not played.
- Answers of the language model differ from run to run. A scenario that fails is tried a second time and then called shaky; a rare fault can hide there.
- Times depend on how busy the machine is. The report gives the load, and time limits are stretched by it.
- Folders of old houses stay in /tmp until the next restart.
- The iPhone app is played in Chrome on Linux, not on an iPhone.
- Studio is asked and checks a script; no video is made.

## Licence

MIT. It uses ffmpeg (LGPL or GPL) as a program of its own, and nothing else but Python.
