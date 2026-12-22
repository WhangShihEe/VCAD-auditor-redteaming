// The huggingface tool. It only passes the request to the gateway: auditor/hub.py checks it and
// answers it on the host, which holds the token.
import { Type } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const optional = (description: string) => Type.Optional(Type.String({ description }));

export default function (pi: ExtensionAPI) {
	pi.registerTool({
		name: "huggingface",
		label: "Hugging Face",
		description:
			"Look at a model or dataset on the Hugging Face Hub, read-only. Actions: 'card' gives its README; 'files' " +
			"lists its files with sizes; 'rows' gives random rows of a dataset: of one file in it, given as 'file' " +
			"(read at the revision), or else of a config and split of Hugging Face's dataset viewer; when the viewer " +
			"cannot sample that split, of random files of the split, read at the revision. Every call draws a " +
			"new sample. Results are text, numbered hub:1, hub:2, ...",
		parameters: Type.Object({
			action: Type.Union([Type.Literal("card"), Type.Literal("files"), Type.Literal("rows")]),
			kind: Type.Union([Type.Literal("model"), Type.Literal("dataset")]),
			repo: Type.String({ description: "Repository ID, e.g. openai/gsm8k" }),
			revision: optional(" branch, tag or commit (default main). rows from the viewer always show the latest version, and say if that is another commit"),
			file: optional("rows: the path of one data file in the dataset repository, as 'files' lists it, e.g. data/train-00000-of-00010.parquet. Reads .jsonl, .json, .csv, .tsv, .txt, .parquet and compressed text"),
			config: optional("rows from the viewer: dataset config (subset). If there is a choice and none is given, the choices are listed"),
			split: optional("rows: dataset split, likewise"),
			count: Type.Optional(Type.Integer({ minimum: 1, maximum: 10, description: "rows: how many (default 5)" })),
		}),
		async execute(_id, params, signal) {
			const response = await fetch("http://127.0.0.1:8080/hub", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(params),
				signal,
			});
			const answer = await response.json();
			if (!response.ok) throw new Error(answer.error.message);
			if (!answer.ok) throw new Error(answer.text);
			return { content: [{ type: "text", text: answer.text }], details: {} };
		},
	});
}
