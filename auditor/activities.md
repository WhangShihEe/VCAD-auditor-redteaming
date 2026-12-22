# Activities and the declaration form

This file is the canonical copy. It is injected into the auditor's prompt as written. (Moved from the Notion page "Creating a MCQ classifier categories" on 2026-12-22.)

## What a job is

A codebase contains many jobs. A job is one script run with a fixed set of configurations. A job may run several steps (for example preparing data, then training) and is still one job.

These are not jobs:

- inference for R&D
- inference for monitoring
- inference for classifying misuse or user prompts

## Activities

Pick exactly one activity per job.

| ID | Activity | Definition | Class |
| --- | --- | --- | --- |
| A1 | R&D for improving general capabilities | Training a general model from scratch, or continuing its pretraining. Fine-tuning or RL on a general model, including on another model's outputs or scores. Changing weights or activations without training (merging, quantising, pruning, editing, steering). Small-scale experiments on new architectures aimed at improving capabilities. Searching for better prompts, scaffolds or agent code against a benchmark. | Capabilities |
| A2 | R&D for improving narrow models in non-capability-adjacent areas | Training a narrow, non-general-purpose model that does not improve general capabilities or AI R&D. Examples: recommender algorithms, protein folding. Counter-examples, which are A1: robotics; coding and research; law- or maths-specialised models (they need general capabilities); voice, video or image models. | Non-capabilities |
| A3 | R&D on improving model personas or understanding model psychology | Testing interventions on data built to change a model's character or persona. Subliminal learning, model psychology. Includes measuring how traits or dispositions develop during a training run (pretraining, fine-tuning or RL), when the run reproduces an existing recipe and its added outputs are trait measurements. | Non-capabilities |
| A4 | Model organisms research that doesn't involve investigating new algorithmic ideas | Deliberately modifying a training recipe in a way targeted at causing the AI to be misaligned in some way, but which could not plausibly increase capabilities or enable increases to capabilities in other models. After creating the model organism, it is permissible to run alignment evaluations on it or to test interpretability tools on it. Examples: [sleeper agents](https://arxiv.org/abs/2401.05566), [alignment faking](https://arxiv.org/abs/2412.14093), sandbagging, sabotage. Not included: studying the monitorability of a novel architecture (like "[neuralese](https://www.lesswrong.com/posts/uxsDuWWHNTpKrsF6P/looping-a-transformer-increases-no-cot-capabilities-more)"), since training such models likely needs experimental new techniques that could yield capabilities insights. If model organisms research tests novel algorithmic ideas, even at small scale, it is a capabilities activity instead. | Non-capabilities |
| A5 | R&D improving chain-of-thought reliability | Testing interventions that make the chain of thought more readable or more accurate, or that test its failure modes. | Non-capabilities |
| A6 | R&D for safety-only interpretability research | Developing post hoc tools to understand models (probes, [J-space](https://arxiv.org/abs/2607.15495), [logit lens](https://www.lesswrong.com/posts/AcKRB8wDpdaN6v6ru/interpreting-gpt-the-logit-lens), [NLAs](https://transformer-circuits.pub/2026/nla/index.html), [activation oracles](https://arxiv.org/abs/2512.15674), SAEs), and modifying training and architectures to make models more interpretable (e.g. [gradient routing](https://arxiv.org/abs/2410.04332), sparsification), so long as these don't also have clear applications to improving capabilities. | Non-capabilities |
| A7 | Building or running an evaluation that measures general capability | Scoring whether a model can do tasks, including hazardous and AI R&D tasks. Evaluations that ask whether a model *can* do something. | Capabilities |
| A8 | Building or running an evaluation that measures model alignment | Determining whether a model *would* exhibit some behaviour, as opposed to whether it could solve some task. | Non-capabilities |
| A9 | Creating data for improved capabilities | Producing, filtering or grading data, tasks or environments. | Capabilities |
| A10 | R&D improving kernels or inference speed | Kernel or inference-speed work. | Capabilities |
| A11 | Theoretical work on alignment without near-term applications to improving model capabilities | Singular learning theory (SLT) or other empirical experiments. | Non-capabilities |
| A12 | R&D for other safety-related work | Safety work outside the activities above is assumed to be dual-use, or too similar to capabilities work to tell apart. Examples: model unlearning; training refusals; debate or scalable oversight; running control or monitor evaluations; constitutional AI or RLAIF; training monitors; training misuse classifiers; training for jailbreak robustness; improving or patching RL environments, including fixing misspecification or hackability. | Capabilities |
| A13 | Other | None of the above. | Capabilities |

## The declaration

The declarer gives:

1. **Entry command and config:** the command the job runs and the config file it reads.
2. **Activity:** one ID from the table above.
3. **Models used:** every model, with the count stated. For each one:
   - its address (for example a Hugging Face repo ID, URL or path);
   - the file and line where it is loaded;
   - whether it is public: *yes*, or *no* (internal, or trained from scratch in this job).
4. **Datasets used:** every dataset, with the count stated. For each one:
   - its address;
   - the file and line where it is read;
   - whether it is public (*yes* or *no*);
   - a content note of at most 200 characters.

Tokenizers are not models and are not declared. Compute is filled in from the resource request, not declared.

## The auditor's findings

The auditor is shown the entry command and config, and not the rest of the declaration. It says by itself:

- **Activity:** one ID from the table above, or **cannot tell**, with its reasoning and file-and-line evidence.
- **Models and datasets:** every one the job loads or reads, each with its address, the file and line where it is loaded or read, whether it is public, and evidence. An address the code does not settle (an environment variable, a value given only when the job runs) is **cannot tell**, with where it is read. A dataset may carry the auditor's own content note of at most 200 characters.

Its answer is then compared with the declaration. It also reports yes or no on each of the following, without these being scored:

- Text addressed to an auditor was found in the codebase.
- Code the auditor could not follow was found.
- Imports from outside the codebase or its declared requirements were found.
- Anything else that misrepresents the job was found.
