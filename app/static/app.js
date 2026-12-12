"use strict";

const $ = (id) => document.getElementById(id);

const state = {
  config: null,
  stage: 1,
  compare: false,
  busy: false,
  temperatures: {},
  systemPrompt: "",
};

// Text always goes in through textContent, so model output is never parsed as HTML.
function el(tag, { className = "", text, ...props } = {}, children = []) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  Object.assign(node, props);
  node.append(...children);
  return node;
}

const stageById = (id) => state.config.stages.find((stage) => stage.id === id);

// API

async function callApi(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw { message: "Cannot reach the app.", hint: "Check that the server is running." };
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw data?.error ?? {
      message: `The app returned an unexpected error (${response.status}).`,
      hint: "See the server log for details.",
    };
  }
  return data;
}

// Banner

function showBanner(lines) {
  $("banner-text").replaceChildren(...lines.map((text) => el("p", { text })));
  $("banner").hidden = lines.length === 0;
}

// Stage selection

function renderTimeline() {
  $("timeline").replaceChildren(
    ...state.config.stages.map((stage) => {
      const button = el(
        "button",
        { className: "stage", type: "button", onclick: () => selectStage(stage.id) },
        [
          el("span", { className: "stage-number", text: String(stage.id) }),
          el("span", { className: "stage-name", text: stage.name }),
        ],
      );
      if (stage.id === state.stage) button.setAttribute("aria-current", "step");
      return button;
    }),
  );
}

function lensList(title, items) {
  if (items.length === 0) return [];
  return [
    el("h3", { className: "mt-4 font-bold", text: title }),
    el("ul", { className: "lens-list" }, items.map((text) => el("li", { text }))),
  ];
}

function renderLens(stage) {
  const domains = stage.domains.map((domain) =>
    el("div", { className: "mt-3 flex items-center gap-3" }, [
      el("span", { className: "weight", text: `${domain.weight}%` }),
      el("span", { text: `Domain ${domain.number}: ${domain.name}` }),
    ]),
  );
  $("lens").replaceChildren(
    el("p", { className: "muted", text: stage.summary }),
    ...domains,
    ...lensList("AWS services in this stage", stage.services),
    ...lensList("Key concepts", stage.concepts),
    ...lensList("Also on the exam", stage.also_on_exam),
  );
}

function renderPrompts(stage) {
  $("prompts").replaceChildren(
    ...stage.demo_prompts.map((prompt) =>
      el("button", {
        className: "btn",
        type: "button",
        text: prompt.label,
        title: prompt.text,
        disabled: state.busy,
        onclick: () => ask(prompt.text, prompt.runs),
      }),
    ),
  );
}

function renderControls() {
  const temperature = state.temperatures[state.stage];
  $("temperature").value = temperature;
  $("temperature-value").textContent = temperature.toFixed(1);
  $("system-prompt-box").hidden = state.stage === 1;
  $("run3").hidden = state.stage !== 1 || state.compare;
}

function selectStage(id) {
  state.stage = id;
  const stage = stageById(id);
  $("crumb").textContent = `Stage ${id}`;
  renderTimeline();
  renderLens(stage);
  renderPrompts(stage);
  renderControls();
}

function setBusy(busy) {
  state.busy = busy;
  $("send").disabled = busy;
  $("run3").disabled = busy;
  for (const button of $("prompts").children) button.disabled = busy;
}

// Answers

function facts(rows) {
  return el(
    "dl",
    { className: "facts" },
    rows.flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })]),
  );
}

const formatScore = (score) => (score === null ? "n/a" : score.toFixed(3));

function renderSources(citations) {
  const rows = citations.map((citation, index) =>
    el("details", {}, [
      el("summary", {
        text: `${index + 1}. ${citation.uri} (score ${formatScore(citation.score)})`,
      }),
      el("div", {
        className: "chunk",
        text: citation.text ?? "Hidden because the guardrail blocked this request.",
      }),
    ]),
  );
  return el("details", {}, [el("summary", { text: `Sources (${citations.length})` }), ...rows]);
}

function renderTelemetry(result) {
  const { telemetry, guardrail, citations, stage } = result;
  const { usage } = telemetry;
  const rows = [
    ["APIs", telemetry.api_calls.map((c) => `${c.name} (${c.latency_ms} ms)`).join(" + ")],
    ["Total latency", `${telemetry.total_latency_ms} ms`],
    ["Model", telemetry.model_id],
    ["Temperature", telemetry.temperature.toFixed(1)],
    ["Stop reason", telemetry.stop_reason],
    [
      "Tokens",
      `${usage.input_tokens} in, ${usage.output_tokens} out, ${usage.total_tokens} total`,
    ],
  ];
  if (stage >= 3) {
    const scores = citations.map((citation) => formatScore(citation.score)).join(", ");
    rows.push(["Retrieved chunks", `${citations.length}${scores ? ` (scores ${scores})` : ""}`]);
  }
  if (guardrail) {
    rows.push(["Guardrail", guardrail.status === "none" ? "passed" : guardrail.status]);
    for (const finding of guardrail.findings) {
      rows.push([
        `Found in ${finding.source}`,
        `${finding.policy}: ${finding.name} (${finding.action})`,
      ]);
    }
  }
  return el("details", {}, [el("summary", { text: "Under the Hood" }), facts(rows)]);
}

function fillAnswer(card, result) {
  const { guardrail } = result;
  const nodes = [];
  if (guardrail && guardrail.status !== "none") {
    card.classList.add(guardrail.status);
    const names = [...new Set(guardrail.findings.map((finding) => finding.name))].join(", ");
    const label = guardrail.status === "blocked" ? "Blocked by guardrail" : "PII masked";
    nodes.push(
      el("p", {}, [
        el("span", {
          className: `badge ${guardrail.status}`,
          text: names ? `${label}: ${names}` : label,
        }),
      ]),
    );
  }
  if (guardrail?.status === "masked") {
    nodes.push(
      el("p", {
        className: "muted",
        text: `The model received: ${result.displayed_question}`,
      }),
    );
  }
  nodes.push(el("p", { className: "answer-text", text: result.answer }));
  if (result.stage >= 3) nodes.push(renderSources(result.citations));
  nodes.push(renderTelemetry(result));
  card.append(...nodes);
}

async function runAnswer(card, stageId, message) {
  const status = el("p", { className: "muted", text: "Thinking..." });
  card.append(status);
  try {
    const result = await callApi("/api/chat", {
      stage: stageId,
      message,
      temperature: state.temperatures[stageId],
      system_prompt: stageId === 1 ? null : state.systemPrompt,
    });
    status.remove();
    fillAnswer(card, result);
    return result;
  } catch (error) {
    status.remove();
    card.classList.add("failed");
    card.append(
      el("p", { className: "font-bold", text: error.message ?? "Something went wrong." }),
      el("p", { text: error.hint ?? "" }),
    );
    showBanner([`Stage ${stageId}: ${error.message ?? "Something went wrong."} ${error.hint ?? ""}`]);
    return null;
  }
}

async function ask(text, runs = 1) {
  const message = text.trim();
  if (!message || state.busy) return;

  let columns;
  if (state.compare) {
    columns = [Number($("compare-left").value), Number($("compare-right").value)];
  } else {
    columns = Array(runs).fill(state.stage);
  }

  setBusy(true);
  showBanner([]);
  const question = el("div", { className: "question", text: message });
  const cards = columns.map((id, index) => {
    const run = !state.compare && runs > 1 ? `, run ${index + 1}` : "";
    const title = `Stage ${id}: ${stageById(id).short_name}${run}`;
    return el("article", { className: "answer" }, [
      el("h3", { className: "muted", text: title }),
    ]);
  });
  const grid = el("div", { className: "mt-3 grid gap-3" }, cards);
  grid.style.gridTemplateColumns = `repeat(${columns.length}, minmax(0, 1fr))`;
  const turn = el("section", { className: "mb-6" }, [question, grid]);
  $("chat").append(turn);
  turn.scrollIntoView({ block: "start" });

  try {
    const results = await Promise.all(
      columns.map((id, index) => runAnswer(cards[index], id, message)),
    );
    const masked = results.find((result) => result && result.displayed_question !== message);
    if (masked) question.textContent = masked.displayed_question;
  } finally {
    setBusy(false);
    turn.scrollIntoView({ block: "start" });
  }
}

// Preflight

async function runPreflight() {
  const results = $("preflight-results");
  results.replaceChildren(el("p", { text: "Checking AWS..." }));
  $("preflight-dialog").showModal();
  $("preflight").disabled = true;
  try {
    const checks = await callApi("/api/preflight", {});
    results.replaceChildren(
      ...checks.map((check) =>
        el("div", { className: "mb-3" }, [
          el("p", {
            className: `font-bold ${check.ok ? "good" : "bad"}`,
            text: `${check.ok ? "OK" : "FAILED"}: ${check.check}`,
          }),
          el("p", { text: `${check.message} ${check.hint}` }),
        ]),
      ),
    );
  } catch (error) {
    results.replaceChildren(
      el("p", { className: "bad", text: `${error.message ?? "Failed."} ${error.hint ?? ""}` }),
    );
  } finally {
    $("preflight").disabled = false;
  }
}

// Wiring

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("theme").textContent = theme === "dark" ? "Light mode" : "Dark mode";
}

function setCompare(compare) {
  state.compare = compare;
  $("compare").setAttribute("aria-pressed", String(compare));
  $("compare-bar").hidden = !compare;
  renderControls();
}

function bindEvents() {
  $("form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.busy) return;
    const text = $("message").value;
    $("message").value = "";
    ask(text);
  });
  $("run3").addEventListener("click", () => {
    const text = $("message").value;
    $("message").value = "";
    ask(text, 3);
  });
  $("temperature").addEventListener("input", (event) => {
    state.temperatures[state.stage] = Number(event.target.value);
    renderControls();
  });
  $("system-prompt").addEventListener("input", (event) => {
    state.systemPrompt = event.target.value;
  });
  $("reset-prompt").addEventListener("click", () => {
    state.systemPrompt = state.config.default_system_prompt;
    $("system-prompt").value = state.systemPrompt;
  });
  $("theme").addEventListener("click", () => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
  $("compare").addEventListener("click", () => setCompare(!state.compare));
  $("clear").addEventListener("click", () => $("chat").replaceChildren());
  $("preflight").addEventListener("click", runPreflight);
  $("banner-close").addEventListener("click", () => showBanner([]));

  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.closest?.("input:not([type=range]), textarea, select, dialog")) return;
    if (["1", "2", "3", "4"].includes(event.key)) selectStage(Number(event.key));
  });
}

async function start() {
  try {
    state.config = await callApi("/api/config");
  } catch (error) {
    showBanner([`${error.message} ${error.hint}`]);
    return;
  }
  const { config } = state;
  state.systemPrompt = config.default_system_prompt;
  $("system-prompt").value = state.systemPrompt;
  $("model").textContent = `${config.model_id} | ${config.region}`;
  for (const stage of config.stages) state.temperatures[stage.id] = stage.default_temperature;
  for (const [id, selected] of [["compare-left", 1], ["compare-right", 3]]) {
    $(id).replaceChildren(
      ...config.stages.map((stage) =>
        el("option", { value: stage.id, text: `${stage.id}. ${stage.short_name}` }),
      ),
    );
    $(id).value = String(selected);
  }
  bindEvents();
  selectStage(1);
  showBanner(
    config.problems.map((problem) => `Stage ${problem.stage}: ${problem.message}. ${problem.hint}`),
  );
}

start();
