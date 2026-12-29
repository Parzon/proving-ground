# Proving ground

Proves that all the projects of a home server work together, by using them as their owner would.

**Status:** works, first version of 29 December 2026.

## What it does

Every project tests itself; nobody tests the whole. The proving ground speaks to the house with several voices, with noise in the room, listens to the answer, presses the buttons, breaks things in the middle, and then counts what is really on the disk.

```
110 of 111 work, 1 broken.

  BROKEN  With the owner's own list of agents every sentence goes where it belongs  (never worked, first tried 29 Dec 16:25)

  works   a day: 17, talking: 28, broken parts: 20, link, files, clock: 14, new projects: 18, devices: 13

...

The machine had a load of 6 to 14 on 24 processors; times are to be read with that.
End of speech to first sound, agent chosen at once: 0.7 s; to the answer 0.8 s, slowest 6.7 s (103 requests)
End of speech to first sound, agent chosen by the model: 0.7 s; to the answer 2.5 s, slowest 6.8 s (10 requests)
```

That is the run of 29 December, 16:08. The broken line was no fault of a project: the owner's list had got a new agent, and the scenario did not know it yet. When something is broken, a part "To repair" follows with what was expected, what came, and the command that plays it again on the same commits. The first lines are for the owner, the rest for whoever repairs it: what was expected, what came, since when, after which commit, and the command that plays it again.

- **Real programs, invented house.** For each scenario the committed versions of the projects start on free ports, with invented notes, ideas, queues, meetings and lamps. A fence in the kernel keeps them away from the owner's files and from the live services ([why](docs/decisions/0001-a-fence-not-only-settings.md)).
- **Real devices, as far as a server has them.** The iPhone app runs in a real Chrome with a sound file as its microphone; the room device hears a scene from a file.
- **Real sound.** Requests are spoken, mixed with noise and sent as a phone sends them; every spoken answer is transcribed again and compared.
- **Broken on purpose.** Services are killed in the middle, the model's queue is full, connections are slow and drop, files are damaged, the clock goes over midnight. Afterwards nothing may be lost, doubled, or claimed as done when it is not.
- **Scenarios are text.** 112 of them in [scenarios/](scenarios/README.md).

## Run it

Needs Linux 6.12 or newer, git, ffmpeg, [uv](https://docs.astral.sh/uv/), the sibling projects in `~/projects`, a speech service ([cpu-voice](https://github.com/Parzon/cpu-voice)) and a language model on their usual ports. The clock tests need gcc.

```bash
git clone https://github.com/Parzon/proving-ground && cd proving-ground
./check
./proving-ground list
./proving-ground run --only talking                    # a group, or one scenario by its id
./proving-ground run --at orchestrator=feat/house      # another commit than main
./proving-ground run                                   # everything, about 17 minutes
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
