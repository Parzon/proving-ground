# Architecture

Four zoom levels (the C4 model). Stop reading when you know enough. Every diagram must be true today.

## Level 1: Context
Each project of the house tests itself. The proving ground plays the owner and tests all of them together: it speaks, listens, presses buttons, breaks things, and then looks at what is really on the disk.

```mermaid
flowchart LR
  owner([Owner]) -->|"does it all work?"| ground[Proving ground]
  builders([Builders]) -->|"how do I repeat it?"| ground
  ground -->|"speaks to, breaks, looks at"| copies[Copies of the projects in a throwaway house]
  ground -->|"only looks, every night"| live[The live services]
  copies -->|share| model[Language model]
  ground & copies -->|share| speech[Speech service]
  ground -->|one line a night| recorder[Flight Recorder]
```

What it is not: it repairs nothing and changes no project.

## Level 2: Containers

```mermaid
flowchart LR
  ground["proving-ground (Python, a command)"]
  scenarios[("scenarios/*.toml")] --> ground
  repos[("~/projects/NAME (git)")] -->|"git archive"| builds[("builds/NAME/COMMIT")]
  ground --> phone
  subgraph house ["one house for each scenario: /tmp/proving-ground-..."]
    voice[orchestrator] ~~~ bridge[home-inbox] ~~~ cockpit[flight-deck] ~~~ recorder[flight-recorder]
    files[("invented files")]
  end
  builds --> house
  phone{{"link: phone"}} --> voice
  voice & bridge & cockpit --> modellink{{"link: model, one request at a time"}} --> model["llama-server :9931"]
  voice --> speechlink{{"link: speech"}} --> speech["cpu-voice :9961, or a copy"]
  ground --> results[("results.jsonl, report.txt")]
```

| Container | Technology | Runs as | Lost if it dies |
|---|---|---|---|
| Proving ground | Python 3.12, standard library only, Landlock, ffmpeg | a command, a systemd unit for a whole run | The scenario that was playing; started again it goes on after the last result |
| House | the real programs behind a fence, on free ports | child processes; they end with the command | Nothing: it is invented |
| Links | threads of the command | | |
| Builds | folders, one for each commit | files | Nothing, made again |
| Results | one JSON line for each scenario | a file | At most the line being written |

## Level 3: Components

```mermaid
flowchart TB
  main["__main__"] --> agent & runner & report & night & scenario & snapshot
  runner --> acting & lab & results
  agent --> report --> results
  acting --> devices --> browser
  acting --> phone & world & judging & sound & lab
  lab --> clock & hub & programs & link & world & snapshot & settings
  programs -.starts through.-> fence
  lab -.starts.-> stand_ins
  night --> live & sound
```

| Module | One job | Needs | Pure? |
|---|---|---|---|
| `settings` | Where everything is | | reads one file |
| `snapshot` | A project exactly as committed, in a folder of its own | | git, uv |
| `fence` | Become a program that can write and reach only what is named | | the kernel |
| `programs` | Start, kill, restart a program behind the fence | `fence` | processes |
| `link` | A piece of network that can be slow, busy, dead or lossy | | sockets |
| `world` | The invented house, and counting what is in it | | files |
| `hub` | An invented home for Jarvis, with lamps that can be deaf | | sockets |
| `stand_ins` | Agents that are slow, ask first, or break | | a program |
| `clock` | Another time of day for the programs of one house (`clock.c`, loaded before the C library) | | gcc |
| `lab` | One house: files, links and programs wired together | the eight above | no |
| `sound` | The owner's mouth and ears | | speech service, ffmpeg |
| `phone` | A device that keeps to the contract of the orchestrator | | network |
| `browser` | A real Chrome that hears a file instead of a microphone | `programs` | a process |
| `devices` | The steps with the app, the room, a recorded meeting, a script | `browser`, `lab`, `sound` | no |
| `scenario` | Read scenarios and name mistakes | `link`, `sound`, `world` for their words | reads files |
| `judging` | Compare what came with what was expected | `sound` | yes |
| `acting` | One method for each word of a scenario | `lab`, `phone`, `judging` | no |
| `runner` | Play, play again when it failed, look at what must always hold | `acting`, `results` | mostly |
| `results` | Keep results; since when is it broken; what is left to do | | one file |
| `report` | The text a busy person reads | `results` | yes |
| `agent` | Tell the voice how the last run went | `results`, `report` | yes |
| `live` | One harmless look at one live service | | network |
| `night` | All looks, one line | `live`, `sound` | judging yes |
| `__main__` | Command line | all | no |

## Level 4: Code

**The life of a result**

```mermaid
stateDiagram-v2
  [*] --> waits: an agent or program is not there yet
  [*] --> first: played
  first --> works
  first --> second: something was wrong
  second --> shaky: worked this time
  second --> broken
  second --> spoilt: the test itself could not run, twice
```

**What a lost answer is.** `link` can break a POST in two places. `lose-request`: the target never sees it. `lose-answer`: the target has begun to answer, so it has done the work, and the phone does not know. Only the second one finds programs that do things twice.

## Across all levels
- **Where state lives.** Results are written by `results` only. A house belongs to one scenario and is left in /tmp for whoever wants to look.
- **The owner's data.** The fence is put up by the kernel before a program starts: it cannot open the owner's folders and cannot reach the live services, whatever its settings say. See [decision 1](decisions/0001-a-fence-not-only-settings.md).
- **What comes in from outside.** Answers of the programs are text to compare, never commands.
- **When the power goes.** `run` goes on with the scenario that was playing. Programs of a house end with the command (a death signal from the kernel).
