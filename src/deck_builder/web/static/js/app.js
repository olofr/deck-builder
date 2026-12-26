/** Main tabletop web application controller. */

import {
  createMatch,
  fetchCatalog,
  postAction,
  restartMatch,
  stepAiTurn,
  undoMatch,
} from "./api.js";
import { renderBoard } from "./board.js";

const appState = {
  catalog: null,
  match: null,
  busy: false,
  aiTimer: null,
};

function showToast(msg) {
  const toast = document.getElementById("toast");
  toast.textContent = msg;
  toast.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => toast.classList.add("hidden"), 2800);
}

function clearAiTimer() {
  if (appState.aiTimer !== null) {
    clearTimeout(appState.aiTimer);
    appState.aiTimer = null;
  }
}

function populateSetupForm(catalog) {
  const rulesetSel = document.getElementById("select-ruleset");
  const advSel = document.getElementById("select-adversary");
  const policySel = document.getElementById("select-policy");
  const playersSel = document.getElementById("select-players");
  const humansSel = document.getElementById("select-humans");

  rulesetSel.replaceChildren();
  for (const r of catalog.rulesets) {
    const opt = document.createElement("option");
    opt.value = r.id;
    opt.textContent = r.name;
    if (r.id === "grand_heist_coop") opt.selected = true;
    rulesetSel.appendChild(opt);
  }

  policySel.replaceChildren();
  for (const pol of catalog.policies) {
    const opt = document.createElement("option");
    opt.value = pol;
    opt.textContent = pol;
    if (pol === "coop") opt.selected = true;
    policySel.appendChild(opt);
  }

  const updateAdversaryInfo = () => {
    const selected = catalog.adversaries.find((a) => a.id === advSel.value);
    if (!selected) return;
    const intentNames = selected.intents.map((i) => i.name).join(", ");
    document.getElementById("adversary-description").textContent =
      `Escalates +${selected.escalation_damage} dmg every ${selected.escalation_interval} rounds. Intents: ${intentNames}.`;
  };

  const syncAdversaryOptions = (selectedRuleset) => {
    const allowedIds =
      selectedRuleset.adversary_ids && selectedRuleset.adversary_ids.length > 0
        ? new Set(selectedRuleset.adversary_ids)
        : null;
    const prevValue = advSel.value;
    advSel.replaceChildren();
    const filtered = catalog.adversaries.filter((a) => !allowedIds || allowedIds.has(a.id));
    for (const a of filtered) {
      const opt = document.createElement("option");
      opt.value = a.id;
      opt.textContent =
        selectedRuleset.phase_module === "multi_phase"
          ? `${a.name} (3-Act Security)`
          : `${a.name} (${a.base_hp}+${a.hp_per_player}/p HP)`;
      advSel.appendChild(opt);
    }
    if (allowedIds && allowedIds.has(prevValue)) {
      advSel.value = prevValue;
    } else if (selectedRuleset.default_adversary_id) {
      advSel.value = selectedRuleset.default_adversary_id;
    }
    updateAdversaryInfo();
  };

  const updateRulesetInfo = () => {
    const selected = catalog.rulesets.find((r) => r.id === rulesetSel.value);
    if (!selected) return;
    document.getElementById("ruleset-description").textContent = selected.description;
    const modBox = document.getElementById("ruleset-modules");
    modBox.replaceChildren();
    const mods = [
      `econ: ${selected.economy_module}`,
      `market: ${selected.market_module}`,
      `cycle: ${selected.cycling_module}`,
      `order: ${selected.turn_order_module}`,
      `coop: ${selected.coop_module}`,
      `identity: ${selected.identity_module}`,
      `phase: ${selected.phase_module}`,
    ];
    for (const label of mods) {
      const chip = document.createElement("span");
      chip.className = "meta-tag";
      chip.textContent = label;
      modBox.appendChild(chip);
    }
    syncAdversaryOptions(selected);
  };

  const syncHumanOptions = () => {
    const total = Number(playersSel.value);
    const prev = Math.min(Number(humansSel.value) || 1, total);
    humansSel.replaceChildren();
    for (let h = 1; h <= total; h += 1) {
      const opt = document.createElement("option");
      opt.value = String(h);
      opt.textContent =
        h === total
          ? total === 1
            ? "1 Human (Solo)"
            : `${h} Humans (Hotseat)`
          : `${h} Human${h > 1 ? "s" : ""} + ${total - h} AI`;
      if (h === prev) opt.selected = true;
      humansSel.appendChild(opt);
    }
  };

  rulesetSel.addEventListener("change", updateRulesetInfo);
  advSel.addEventListener("change", updateAdversaryInfo);
  playersSel.addEventListener("change", syncHumanOptions);

  updateRulesetInfo();
  syncHumanOptions();
}

function openSetupModal() {
  clearAiTimer();
  const closeBtn = document.getElementById("btn-close-setup");
  closeBtn.classList.toggle("hidden", !appState.match);
  document.getElementById("setup-modal").classList.remove("hidden");
  document.getElementById("end-modal").classList.add("hidden");
}

function closeSetupModal() {
  document.getElementById("setup-modal").classList.add("hidden");
  scheduleAiIfNeeded();
}

function openTargetModal(cardMeta, actions) {
  const modal = document.getElementById("target-modal");
  const desc = document.getElementById("target-card-desc");
  const options = document.getElementById("target-options");
  desc.textContent = `${cardMeta.name} — ${cardMeta.summary_text}`;
  options.replaceChildren();

  for (const act of actions) {
    const p = appState.match.players[act.target_player];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-subtle";
    btn.textContent = `Target ${p.agent_label} (Hand ${p.hand_count}, Deck ${p.draw_count})`;
    btn.addEventListener("click", () => {
      modal.classList.add("hidden");
      dispatchAction(act.index);
    });
    options.appendChild(btn);
  }
  modal.classList.remove("hidden");
}

function applyMatchView(matchView) {
  appState.match = matchView;
  renderBoard(matchView, appState.catalog, {
    onAction: (actionIndex) => dispatchAction(actionIndex),
    onPlayHandCard: (cardMeta, acts) => {
      if (acts.length === 1) {
        dispatchAction(acts[0].index);
      } else {
        openTargetModal(cardMeta, acts);
      }
    },
    onGiftCard: (cardMeta, acts) => {
      if (acts.length === 1) {
        dispatchAction(acts[0].index);
      } else {
        openTargetModal(cardMeta, acts);
      }
    },
    onStepAiNow: () => executeAiStep(),
    onRestart: () => handleRestart(),
    onOpenSetup: () => openSetupModal(),
  });
  scheduleAiIfNeeded();
}

function scheduleAiIfNeeded() {
  clearAiTimer();
  const m = appState.match;
  if (!m || m.status !== "ongoing" || m.is_human_turn) return;
  if (!document.getElementById("setup-modal").classList.contains("hidden")) return;

  const fast = document.getElementById("fast-ai-toggle").checked;
  const delayMs = fast ? 120 : 520;
  appState.aiTimer = setTimeout(() => executeAiStep(), delayMs);
}

async function executeAiStep() {
  if (!appState.match || appState.busy) return;
  clearAiTimer();
  appState.busy = true;
  try {
    const updated = await stepAiTurn(appState.match.match_id);
    applyMatchView(updated);
  } catch (err) {
    showToast(err.message);
  } finally {
    appState.busy = false;
  }
}

async function dispatchAction(actionIndex, playAll = false) {
  if (!appState.match || appState.busy) return;
  clearAiTimer();
  appState.busy = true;
  try {
    const updated = await postAction(appState.match.match_id, {
      action_index: playAll ? null : actionIndex,
      play_all: playAll,
    });
    applyMatchView(updated);
  } catch (err) {
    showToast(err.message);
  } finally {
    appState.busy = false;
  }
}

async function handleUndo() {
  if (!appState.match || !appState.match.can_undo || appState.busy) return;
  clearAiTimer();
  appState.busy = true;
  try {
    const updated = await undoMatch(appState.match.match_id);
    applyMatchView(updated);
    showToast("Undid last action");
  } catch (err) {
    showToast(err.message);
  } finally {
    appState.busy = false;
  }
}

async function handleRestart() {
  if (!appState.match || appState.busy) return;
  clearAiTimer();
  appState.busy = true;
  try {
    const updated = await restartMatch(appState.match.match_id);
    applyMatchView(updated);
    showToast(`Restarted seed #${updated.seed}`);
  } catch (err) {
    showToast(err.message);
  } finally {
    appState.busy = false;
  }
}

function toggleLogDrawer() {
  const drawer = document.getElementById("log-drawer");
  const btn = document.getElementById("btn-toggle-log");
  const isHidden = drawer.classList.toggle("hidden");
  btn.setAttribute("aria-expanded", String(!isHidden));
}

function wireControls() {
  document.getElementById("setup-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (appState.busy) return;
    const form = new FormData(ev.currentTarget);
    const seedRaw = String(form.get("seed") || "").trim();
    const payload = {
      ruleset: String(form.get("ruleset")),
      adversary: String(form.get("adversary")),
      players: Number(form.get("players")),
      humans: Number(form.get("humans")),
      ai_policy: String(form.get("ai_policy")),
      seed: seedRaw === "" ? null : Number(seedRaw),
    };

    appState.busy = true;
    try {
      const matchView = await createMatch(payload);
      document.getElementById("setup-modal").classList.add("hidden");
      applyMatchView(matchView);
    } catch (err) {
      showToast(err.message);
    } finally {
      appState.busy = false;
    }
  });

  document.getElementById("btn-new-match").addEventListener("click", openSetupModal);
  document.getElementById("btn-close-setup").addEventListener("click", closeSetupModal);
  document.getElementById("btn-undo").addEventListener("click", handleUndo);
  document.getElementById("btn-restart").addEventListener("click", handleRestart);
  document.getElementById("btn-toggle-log").addEventListener("click", toggleLogDrawer);
  document.getElementById("btn-close-log").addEventListener("click", toggleLogDrawer);
  document.getElementById("btn-cancel-target").addEventListener("click", () => {
    document.getElementById("target-modal").classList.add("hidden");
  });

  document.getElementById("btn-play-all").addEventListener("click", () => {
    if (appState.match && appState.match.can_play_all) {
      dispatchAction(null, true);
    }
  });

  document.getElementById("btn-end-turn").addEventListener("click", (ev) => {
    const idx = ev.currentTarget.dataset.actionIndex;
    if (idx !== "") dispatchAction(Number(idx));
  });

  document.getElementById("btn-withdraw-pool").addEventListener("click", (ev) => {
    const idx = ev.currentTarget.dataset.actionIndex;
    if (idx !== "") dispatchAction(Number(idx));
  });

  document.getElementById("btn-deposit-pool").addEventListener("click", (ev) => {
    const idx = ev.currentTarget.dataset.actionIndex;
    if (idx !== "") dispatchAction(Number(idx));
  });

  document.getElementById("btn-bribe-cover").addEventListener("click", (ev) => {
    const idx = ev.currentTarget.dataset.actionIndex;
    if (idx !== "") dispatchAction(Number(idx));
  });

  document.getElementById("btn-cool-heat").addEventListener("click", (ev) => {
    const idx = ev.currentTarget.dataset.actionIndex;
    if (idx !== "") dispatchAction(Number(idx));
  });

  // Keyboard shortcuts when no input/modal is blocking
  document.addEventListener("keydown", (ev) => {
    if (ev.target instanceof HTMLInputElement || ev.target instanceof HTMLSelectElement) return;
    const setupOpen = !document.getElementById("setup-modal").classList.contains("hidden");
    const targetOpen = !document.getElementById("target-modal").classList.contains("hidden");
    if (setupOpen || targetOpen) return;

    const key = ev.key.toLowerCase();
    if (key === "l") {
      toggleLogDrawer();
    } else if (key === "z" && appState.match && appState.match.can_undo) {
      handleUndo();
    } else if (key === "a" && appState.match && appState.match.can_play_all) {
      dispatchAction(null, true);
    } else if (key === "e") {
      const idx = document.getElementById("btn-end-turn").dataset.actionIndex;
      if (idx !== "") dispatchAction(Number(idx));
    }
  });
}

async function init() {
  wireControls();
  try {
    appState.catalog = await fetchCatalog();
    populateSetupForm(appState.catalog);
  } catch (err) {
    showToast(`Failed to load game catalog: ${err.message}`);
  }
}

init();
