# Proving ground

Proves that all the projects of a home server work together, by using them as their owner would.

**Status:** works, first version of 29 December 2026.

## What it does

Every project tests itself; nobody tests the whole. The proving ground speaks to the house with several voices, with noise in the room, listens to the answer, presses the buttons, breaks things in the middle, and then counts what is really on the disk.

```
@@REPORT@@
```

The first lines are for the owner, the rest for whoever repairs it: what was expected, what came, since when, after which commit, and the command that plays it again.

- **Real programs, invented house.** For each scenario the committed versions of the projects start on free ports, with invented notes, ideas and queues. A fence in the kernel keeps them away from the owner's files and from the live services ([why](docs/decisions/0001-a-fence-not-only-settings.md)).
- **Real sound.** Requests are spoken, mixed with noise and sent as a phone sends them; every spoken answer is transcribed again and compared.
- **Broken on purpose.** Services are killed in the middle, the model's queue is full, connections are slow and drop, files are damaged, the clock goes over midnight. Afterwards nothing may be lost, doubled, or claimed as done when it is not.
- **Scenarios are text.** @@NUMBER@@ of them in [scenarios/](scenarios/README.md).

## Run it

Needs Linux 6.12 or newer, git, ffmpeg, [uv](https://docs.astral.sh/uv/), the sibling projects in `~/projects`, a speech service ([cpu-voice](https://github.com/Parzon/cpu-voice)) and a language model on their usual ports. The clock tests need [libfaketime](https://github.com/wolfcw/libfaketime).

```bash
git clone https://github.com/Parzon/proving-ground && cd proving-ground
./check
./proving-ground list
./proving-ground run --only talking                    # a group, or one scenario by its id
./proving-ground run --at orchestrator=feat/house      # another commit than main
./proving-ground run                                   # everything, about @@MINUTES@@ minutes
```

A whole run is better a unit of its own, so that it survives the end of a login. Started again it goes on where it was cut off:

```bash
systemd-run --user --unit=proving-ground-run ~/projects/proving-ground/proving-ground run
```

**Every night:** `proving-ground night --note` only looks at the live services and writes one line to [Flight Recorder](https://github.com/Parzon/flight-recorder):

```
@@NIGHT@@
```

**For the voice:** `proving-ground agent` tells how the last run went; the suggested entry is in [docs/agent.toml](docs/agent.toml).

Paths and ports are in `settings.toml` in `~/local-ai/private/proving-ground` (or `$PROVING_GROUND`); the names and defaults are in [settings.py](src/proving_ground/settings.py).

## How it is built

Python 3.12 and its standard library. See [docs/architecture.md](docs/architecture.md). Decisions that are hard to reverse are in [docs/decisions/](docs/decisions/).

## Limits

- The voices are computer voices. They find what breaks between the programs, not how well one person is understood.
- The house has no systemd, so switching services in the cockpit is not played.
- Answers of the language model differ from run to run. A scenario that fails is tried a second time and then called shaky; a rare fault can hide there.
- Times depend on how busy the machine is. The report gives the load, and time limits are stretched by it.
- Folders of old houses stay in /tmp until the next restart.
- The iPhone app is not played in a browser; the pretend phone keeps to the same contract.

## Licence

MIT. What it uses and does not contain: libfaketime (GPL-2), ffmpeg (LGPL or GPL), both started as they are.
