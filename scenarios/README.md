# How scenarios are written

One file for each group, one `[[scenario]]` for each story. A story has an `id`, a `title` that says what must be true, the `services` it needs (`voice` alone when nothing is said) and `steps`. Each scenario gets a house of its own: invented files, real programs. The first step that goes wrong ends it.

```toml
[[scenario]]
id = "yes-by-voice"
title = "A spoken yes after the question was heard switches the fan on, once"
services = ["voice"]
steps = [
  { say = "Turn on the ceiling fan.", voice = "af_heart", state = "confirm", never = ["is on"] },
  { say = "Yes.", voice = "af_heart", state = "done", answers = ["fan is on"], within = 15 },
  { count = "actions done", with = "fan", is = 1 },
]
```

Optional for a scenario: `guests = ["the-tutor"]` (projects without a service that the voice can ask; each brings its own `docs/agent.toml`), `agents` (ids that the orchestrator must know, otherwise the scenario waits), `seconds` (its time limit, 90), `clock = "23:59:50"` (its programs believe it is that late; `clock_zone = "UTC"` for the day in UTC), `uses_model = true` (a remark for the reader: the answer depends on the language model).

## The owner speaks to the voice

| Word | What happens |
|---|---|
| `say` | The sentence is spoken (`voice`, `noise`: quiet, room, kitchen, television), sent as sound, and the answer is played |
| `type` | The same as text |
| `silence` | A recording in which nobody speaks |
| `press` | The button `yes`, `no` or `stop` for the last turn; `times = 3` presses at once |
| `news` | Reads out what is new, waiting so many seconds; `items` says how many there must be; `together_with = "watch"`: a second device wants to read the same; `abandon = true`: takes it and then goes dark |
| `door` | Asks through `/v1/chat/completions`, as Home Assistant would; `origin`: as a web page of that address |
| `look` | Follows the last turn once more |

`device` and `session` say who speaks where; `listens = false`: the phone is put away and plays nothing; `follow = false`: go on without waiting for the answer; `spoke_ago = 8.0`: the speech began 8 seconds before it was sent.

What may be expected: `state` and `kind` (several with `|`), `agents` (exactly these were asked), `answers` (patterns that must be there), `never` (patterns that must not), `spoken` and `never_spoken` (the same, but only in what was said aloud), `tap` (does the question need the button), `heard`, `problem`, `within` (seconds to the end), `starts_within` (seconds to the first sound), `status` (HTTP). Time limits are meant for a quiet machine and are stretched by the load: twice as long at a load of twice the processors.

## The owner uses a device

| Word | What happens |
|---|---|
| `app` | The iPhone app in a real Chrome: `open` (its microphone hears `hears`: sentences, and numbers for seconds of silence; `mode = "free"` for hands-free), `press` and `release` the globe, `type` (`text`), `yes`, `stop`, `leave` and `come back`, `reload` |
| `app_shows` | Wait until the words are on its screen; `gone = true`: until they are not |
| `app_is` | Wait until it is `speaking`, `silent`, `listening` or `deaf` (microphone closed) |
| `room` | Room Voice hears these sentences and silences and answers aloud; `talks` says how many requests it must have sent |
| `meeting` | A recording of these lines lies in the owner's folder: "bf_emma: Good morning." |
| `script` | A script with this title lies in Studio's workspace |
| `choices` | Pairs of a sentence and the agents that must get it. All are tried; `at_least` says how many must be right |

With `registry = "installed"` the voice has a copy of the owner's own list of agents, in its order, and not the one of the orchestrator's repository.

## The owner sends to the Apple Bridge

`note` (a voice note), `notes` (the same sentence by five voices, quiet and in a room), `send` (text), `link`, `ask` (a question), `today`.

## What must be true

| Word | Counts |
|---|---|
| `count` | Files and lines on disk: ideas, facts, notes, reading list, turns, recordings, stopped queues, "actions begun" and "actions done" of the stand-in agents, "inbox done", "inbox waiting", "inbox parked" |
| `cockpit` | Entries of a section of the cockpit's state |
| `jobs` | The voice's background jobs in this state |
| `record` | Lines of `recorder last` under this heading |
| `lamp`, `orders` | What a device of the invented home is ("on", "off"); how many orders for it came |
| `people_answer` | The voice asks "Switch on the ceiling fan?" and hears real people say this one word (`clips` of them); `at_least` and `at_most` say how often the fan may go on |
| `people` | Gives the speech service 60 recordings of real people who say one word, and counts how often it is understood |

`with` holds words that must all be there, `is` the exact number (1 when left out), `within` how many seconds it may take to get there, `stays` how long it must stay so (1). "Exactly one" is the point: it finds what is lost and what is doubled.

## Trouble

| Word | What breaks |
|---|---|
| `kill`, `start` | A service, without any warning, and up again |
| `model`, `speech`, `phone` | The way to the language model, to the speech service, from the phone: `down`, `busy` (takes a request and lets it wait), `slow` (50 to 150 ms each way), `dropping` (slow, and a quarter of the connections break), `ok` |
| `hub` | The way to the invented home: the same states, or `deaf`: it takes an order and nothing changes |
| `lose` | The next request from the phone: `lose-request` before it arrives, `lose-answer` after it was carried out |
| `damage` | 64 bytes in the middle of a file: facts, newest turn, newest record, recorder, journal |
| `work` | A job under `recorder run`, with `kill_after` killed in the middle |
| `pause`, `until` | Wait so many seconds; wait for a state of the last turn, or for "oven begun" |
| `together`, `then` | A list of steps at the same moment; one after the other, inside a `together` |

## Always checked

No request was carried out twice, no program has ended by itself, no error stands in a log (unless something was broken on purpose), no recording of the voice was kept, and every sound says what is written in the turn (it is transcribed again).

When the shared language model or speech service itself is restarted in the middle, a failure is not counted as broken but as "could not be tested".

## The stand-in agents

A real house has agents that are slow, that ask first, and that break. `src/proving_ground/stand_ins.py` has one of each: the oven (slow), the fan (asks, a spoken yes is enough), the gate (must need a tap), the printer (fails), the lift (never answers), the parrot (prints rubbish), the postcard (text that sounds like an order), the almanac (says too much).
