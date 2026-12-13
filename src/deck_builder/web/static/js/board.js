/** Board, market, teammates, playmat, event log, and end-summary renderers. */

import { buildCardElement } from "./cards.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function pct(value, max) {
  if (max <= 0) return "0%";
  return `${Math.max(0, Math.min(100, (value / max) * 100)).toFixed(1)}%`;
}

function actorLabel(actor, players) {
  if (actor === "ADV") return "Adversary";
  if (actor.startsWith("P")) {
    const pid = Number(actor.slice(1));
    const p = players.find((item) => item.player_id === pid);
    if (p) return p.is_human ? `P${pid + 1} (You)` : `P${pid + 1} (AI)`;
  }
  return actor;
}

export function renderBoard(match, catalog, handlers) {
  const cardsById = catalog.cards;
  const isEnergyMode = match.economy_module === "energy_gated";

  renderMetaBar(match);
  renderTurnBanner(match, handlers);
  renderAdversaryPanel(match);
  renderTeamPanel(match);
  renderMarket(match, cardsById, isEnergyMode, handlers);
  renderTeammates(match, cardsById);
  renderPlaymat(match, cardsById, isEnergyMode, handlers);
  renderEventLog(match);
  renderEndModal(match, handlers);
}

function renderMetaBar(match) {
  const bar = document.getElementById("match-meta-bar");
  bar.replaceChildren();
  bar.appendChild(el("span", "meta-tag", match.ruleset_name));
  bar.appendChild(el("span", "meta-tag", `Seed #${match.seed}`));
}

function renderTurnBanner(match, handlers) {
  const banner = document.getElementById("turn-banner");
  banner.replaceChildren();
  banner.className = "turn-banner hidden";

  if (match.status !== "ongoing") return;

  if (!match.is_human_turn && match.active_player_id !== null) {
    const active = match.players[match.active_player_id];
    banner.className = "turn-banner ai-active";
    banner.appendChild(
      el(
        "span",
        "",
        `${active.agent_label} is taking their turn… (watching teammate actions & adversary phase)`,
      ),
    );
    const stepBtn = el("button", "btn btn-subtle", "Step Now");
    stepBtn.type = "button";
    stepBtn.addEventListener("click", () => handlers.onStepAiNow());
    banner.appendChild(stepBtn);
  } else if (match.players.filter((p) => p.is_human).length > 1 && match.active_player_id !== null) {
    banner.className = "turn-banner";
    banner.appendChild(
      el("span", "", `Local Hotseat — Active seat: Human P${match.active_player_id + 1}`),
    );
  }
}

function renderAdversaryPanel(match) {
  const panel = document.getElementById("adversary-panel");
  const adv = match.adversary;
  panel.replaceChildren();

  const topRow = el("div", "status-top-row");
  topRow.appendChild(el("h2", "entity-name", adv.name));
  topRow.appendChild(el("span", "stat-value-mono", `HP ${adv.hp} / ${adv.max_hp}`));
  panel.appendChild(topRow);

  const track = el("div", "meter-track");
  const fill = el("div", "meter-fill meter-adv");
  fill.style.width = pct(adv.hp, adv.max_hp);
  track.appendChild(fill);
  panel.appendChild(track);

  const details = el("div", "adv-detail-row");
  const intentBox = el("div", "intent-callout");
  intentBox.appendChild(el("div", "intent-kicker", "Telegraphed Next Intent"));
  intentBox.appendChild(el("div", "intent-main", adv.next_intent_name));
  const escText = adv.escalation_bonus > 0 ? ` (+${adv.escalation_bonus} escalation)` : "";
  intentBox.appendChild(
    el("div", "intent-effects", `${adv.next_intent_summary}${escText}`),
  );
  details.appendChild(intentBox);

  const threatBox = el("div", "threat-box");
  const thHead = el("div", "threat-header");
  thHead.appendChild(el("span", "", "Threat"));
  thHead.appendChild(el("span", "", `${adv.threat} / ${adv.max_threat}`));
  threatBox.appendChild(thHead);

  const thTrack = el("div", "meter-track");
  thTrack.style.marginBottom = "0.25rem";
  const thFill = el("div", "meter-fill meter-threat");
  thFill.style.width = pct(adv.threat, adv.max_threat);
  thTrack.appendChild(thFill);
  threatBox.appendChild(thTrack);
  threatBox.appendChild(
    el("div", "threat-sub", `Escalation +${adv.escalation_bonus} dmg`),
  );
  details.appendChild(threatBox);

  panel.appendChild(details);
}

function renderTeamPanel(match) {
  const panel = document.getElementById("team-panel");
  panel.replaceChildren();

  const topRow = el("div", "status-top-row");
  topRow.appendChild(el("h2", "entity-name", "Cooperative Team"));
  topRow.appendChild(
    el("span", "stat-value-mono", `Team HP ${match.team_hp} / ${match.max_team_hp}`),
  );
  panel.appendChild(topRow);

  const track = el("div", "meter-track");
  const fill = el("div", "meter-fill meter-team");
  fill.style.width = pct(match.team_hp, match.max_team_hp);
  track.appendChild(fill);
  panel.appendChild(track);

  const badges = el("div", "team-badges");
  badges.appendChild(el("span", "stat-pill pill-round", `Round ${match.round_num} / ${match.max_rounds}`));
  badges.appendChild(el("span", "stat-pill pill-shield", `Team Shield: ${match.team_shield}`));
  if (match.coop_module === "shared_pool" || match.shared_trade_pool > 0) {
    badges.appendChild(
      el(
        "span",
        "stat-pill pill-pool",
        `Shared Trade Pool: ${match.shared_trade_pool} / ${match.max_shared_trade}`,
      ),
    );
  }
  panel.appendChild(badges);

  const queueRow = el("div", "turn-order-strip");
  queueRow.appendChild(el("span", "", "Turn Order:"));
  const fullQueue = [match.active_actor, ...match.turn_queue];
  fullQueue.forEach((actor, idx) => {
    const tokenCls = [
      "turn-token",
      idx === 0 ? "active" : "",
      actor === "ADV" ? "adv" : "",
    ]
      .filter(Boolean)
      .join(" ");
    queueRow.appendChild(el("span", tokenCls, actorLabel(actor, match.players)));
  });
  panel.appendChild(queueRow);
}

function renderMarket(match, cardsById, isEnergyMode, handlers) {
  const container = document.getElementById("market-cards");
  const subtitle = document.getElementById("market-subtitle");
  const meta = document.getElementById("market-meta");
  container.replaceChildren();
  meta.replaceChildren();

  const buyMarketByIdx = new Map();
  const buyMarketById = new Map();
  const giftByIdx = new Map();
  const giftById = new Map();
  let buyAlwaysAction = null;

  for (const act of match.legal_actions) {
    if (act.action_type === "buy_market") {
      if (act.card_index !== null) buyMarketByIdx.set(act.card_index, act);
      if (act.card_id) buyMarketById.set(act.card_id, act);
    } else if (act.action_type === "buy_for_ally") {
      if (act.card_index !== null) {
        if (!giftByIdx.has(act.card_index)) giftByIdx.set(act.card_index, []);
        giftByIdx.get(act.card_index).push(act);
      }
      if (act.card_id) {
        if (!giftById.has(act.card_id)) giftById.set(act.card_id, []);
        giftById.get(act.card_id).push(act);
      }
    } else if (act.action_type === "buy_always_available") {
      buyAlwaysAction = act;
    }
  }

  const giftLabelFor = (giftActs) => {
    if (!giftActs || giftActs.length === 0) return "";
    if (giftActs.length === 1) return `Gift P${giftActs[0].target_player + 1}`;
    return "Gift Ally";
  };

  if (match.market.mode === "trade_row") {
    container.className = "market-grid";
    subtitle.textContent =
      match.coop_module === "card_gifting"
        ? "Rotating trade row — click a card to buy for yourself, or Gift to send it straight to a teammate's discard."
        : "Rotating face-up trade row refilled from the Trade Deck, plus unlimited basic supply.";
    meta.appendChild(el("span", "meta-tag", `Trade Deck: ${match.market.trade_deck_count}`));

    match.market.trade_row.forEach((inst, idx) => {
      const cardMeta = cardsById[inst.card_id];
      const act = buyMarketByIdx.get(idx) || null;
      const gActs = giftByIdx.get(idx) || [];
      container.appendChild(
        buildCardElement({
          meta: cardMeta,
          context: "market",
          isEnergyMode,
          interactive: Boolean(act),
          muted: match.is_human_turn && !act,
          footerLeft: `Slot ${idx + 1}`,
          footerRight: act ? `Buy (${cardMeta.cost})` : `Cost ${cardMeta.cost}`,
          giftButtonLabel: giftLabelFor(gActs),
          onClick: act ? () => handlers.onAction(act.index) : null,
          onGift: gActs.length > 0 ? () => handlers.onGiftCard(cardMeta, gActs) : null,
        }),
      );
    });
  } else {
    container.className = "market-grid fixed-mode";
    subtitle.textContent = "Fixed supply piles — every card type remains available while copies last.";
    meta.appendChild(el("span", "meta-tag", `${match.market.fixed_piles.length} Supply Piles`));

    for (const pile of match.market.fixed_piles) {
      if (pile.count <= 0) continue;
      const cardMeta = cardsById[pile.card_id];
      const act = buyMarketById.get(pile.card_id) || null;
      const gActs = giftById.get(pile.card_id) || [];
      container.appendChild(
        buildCardElement({
          meta: cardMeta,
          context: "market",
          isEnergyMode,
          interactive: Boolean(act),
          muted: match.is_human_turn && !act,
          footerLeft: `Remaining: x${pile.count}`,
          footerRight: act ? `Buy (${cardMeta.cost})` : `Cost ${cardMeta.cost}`,
          giftButtonLabel: giftLabelFor(gActs),
          onClick: act ? () => handlers.onAction(act.index) : null,
          onGift: gActs.length > 0 ? () => handlers.onGiftCard(cardMeta, gActs) : null,
        }),
      );
    }
  }

  if (match.market.always_available_id) {
    const basicMeta = cardsById[match.market.always_available_id];
    container.appendChild(
      buildCardElement({
        meta: basicMeta,
        context: "market",
        isEnergyMode,
        interactive: Boolean(buyAlwaysAction),
        muted: match.is_human_turn && !buyAlwaysAction,
        footerLeft: "Always Available",
        footerRight: buyAlwaysAction ? `Buy (${basicMeta.cost})` : `Cost ${basicMeta.cost}`,
        onClick: buyAlwaysAction ? () => handlers.onAction(buyAlwaysAction.index) : null,
      }),
    );
  }
}

function renderTeammates(match, cardsById) {
  const strip = document.getElementById("teammates-strip");
  strip.replaceChildren();

  for (const p of match.players) {
    const isActive = match.active_player_id === p.player_id;
    const card = el("div", `seat-card${isActive ? " active-seat" : ""}`);

    const header = el("div", "seat-header");
    header.appendChild(
      el("span", "seat-name", `${p.agent_label}${isActive ? " • Active" : ""}`),
    );
    header.appendChild(
      el(
        "span",
        "seat-counts",
        `Hand ${p.hand_count} | Deck ${p.draw_count} | Disc ${p.discard_count}`,
      ),
    );
    card.appendChild(header);

    if (p.role_name) {
      const roleRow = el("div", "seat-role-row");
      const fac = p.role_faction || "neutral";
      roleRow.appendChild(el("span", `faction-chip fac-${fac}`, p.role_name));
      if (p.role_passive) {
        roleRow.appendChild(
          el(
            "span",
            `seat-role-passive${p.role_passive_used ? " used" : ""}`,
            p.role_passive,
          ),
        );
      }
      card.appendChild(roleRow);
    }

    if (p.pending_bonus_trade > 0 || p.pending_bonus_combat > 0) {
      const pending = el("div", "seat-pending");
      if (p.pending_bonus_trade > 0) {
        pending.appendChild(
          el("span", "meta-tag", `Next turn: +${p.pending_bonus_trade} Trade`),
        );
      }
      if (p.pending_bonus_combat > 0) {
        pending.appendChild(
          el("span", "meta-tag", `Next turn: +${p.pending_bonus_combat} Combat`),
        );
      }
      card.appendChild(pending);
    }

    const basesWrap = el("div", "bases-list");
    if (p.bases.length === 0) {
      basesWrap.appendChild(el("span", "zone-hint", "No active bases or outposts"));
    } else {
      for (const b of p.bases) {
        const meta = cardsById[b.card_id];
        const chip = el("div", `base-chip${meta.card_type === "outpost" ? " outpost" : ""}`);
        chip.title = meta.summary_text;
        chip.appendChild(el("span", `faction-chip fac-${meta.faction}`, meta.faction));
        chip.appendChild(el("span", "", meta.name));
        chip.appendChild(
          el("span", "base-def", `Def ${b.current_defense}/${b.max_defense}`),
        );
        basesWrap.appendChild(chip);
      }
    }
    card.appendChild(basesWrap);
    strip.appendChild(card);
  }
}

function renderPlaymat(match, cardsById, isEnergyMode, handlers) {
  const resStrip = document.getElementById("active-player-resources");
  resStrip.replaceChildren();

  // Choose which player's hand/in-play to display (active human, or sole human while AI plays)
  let displayPlayer =
    match.active_player_id !== null ? match.players[match.active_player_id] : match.players[0];
  const humanPlayers = match.players.filter((p) => p.is_human);
  if (!match.is_human_turn && humanPlayers.length === 1) {
    displayPlayer = humanPlayers[0];
  }

  resStrip.appendChild(el("span", "resource-badge res-player", displayPlayer.agent_label));
  resStrip.appendChild(el("span", "resource-badge res-trade", `Trade: ${displayPlayer.trade}`));
  if (isEnergyMode) {
    resStrip.appendChild(
      el("span", "resource-badge res-energy", `Energy: ${displayPlayer.energy}`),
    );
  }

  // Controls
  const btnPlayAll = document.getElementById("btn-play-all");
  const btnEndTurn = document.getElementById("btn-end-turn");
  const btnWithdraw = document.getElementById("btn-withdraw-pool");
  const btnDeposit = document.getElementById("btn-deposit-pool");

  const endAction = match.legal_actions.find((a) => a.action_type === "end_turn") || null;
  const withdrawAction = match.legal_actions.find((a) => a.action_type === "withdraw_trade") || null;
  const depositAction = match.legal_actions.find((a) => a.action_type === "deposit_trade") || null;

  btnPlayAll.classList.toggle("hidden", isEnergyMode);
  btnPlayAll.disabled = !match.can_play_all;
  btnEndTurn.disabled = !endAction;
  btnEndTurn.dataset.actionIndex = endAction ? String(endAction.index) : "";

  btnWithdraw.classList.toggle("hidden", !withdrawAction);
  btnWithdraw.dataset.actionIndex = withdrawAction ? String(withdrawAction.index) : "";
  btnDeposit.classList.toggle("hidden", !depositAction);
  btnDeposit.dataset.actionIndex = depositAction ? String(depositAction.index) : "";

  document.getElementById("btn-undo").disabled = !match.can_undo;
  document.getElementById("btn-restart").disabled = false;

  // Map legal PLAY_CARD and ACTIVATE_SCRAP actions by card_index
  const playByIdx = new Map();
  const scrapByIdx = new Map();
  for (const act of match.legal_actions) {
    if (act.action_type === "play_card" && act.card_index !== null) {
      if (!playByIdx.has(act.card_index)) playByIdx.set(act.card_index, []);
      playByIdx.get(act.card_index).push(act);
    } else if (act.action_type === "activate_scrap" && act.card_index !== null) {
      scrapByIdx.set(act.card_index, act);
    }
  }

  // In-play strip
  const inPlayContainer = document.getElementById("in-play-cards");
  const inPlayHint = document.getElementById("in-play-hint");
  inPlayContainer.replaceChildren();
  const hasScrap = scrapByIdx.size > 0;
  inPlayHint.textContent = hasScrap
    ? "Cards with Scrap abilities can be permanently trashed for a burst"
    : "";

  if (displayPlayer.in_play.length === 0) {
    inPlayContainer.appendChild(el("div", "empty-zone", "No cards played yet this turn."));
  } else {
    displayPlayer.in_play.forEach((inst, idx) => {
      const cardMeta = cardsById[inst.card_id];
      const scrapAct = match.is_human_turn ? scrapByIdx.get(idx) || null : null;
      inPlayContainer.appendChild(
        buildCardElement({
          meta: cardMeta,
          context: "in_play",
          isEnergyMode,
          allyTriggered: inst.ally_triggered,
          interactive: false,
          footerLeft: inst.ally_triggered ? "Synergy fired" : "In play",
          scrapButtonLabel: scrapAct ? `Scrap (${cardMeta.scrap_text})` : "",
          onScrap: scrapAct ? () => handlers.onAction(scrapAct.index) : null,
        }),
      );
    });
  }

  // Hand row
  const handContainer = document.getElementById("hand-cards");
  const handHint = document.getElementById("hand-hint");
  handContainer.replaceChildren();
  handHint.textContent = match.is_human_turn
    ? isEnergyMode
      ? "Click a card to spend Energy and play it"
      : "Click a card to play, or press A for Play All"
    : "Waiting for teammate turn…";

  if (displayPlayer.hand.length === 0) {
    handContainer.appendChild(el("div", "empty-zone", "Hand is empty."));
  } else {
    displayPlayer.hand.forEach((inst, idx) => {
      const cardMeta = cardsById[inst.card_id];
      const acts = match.is_human_turn ? playByIdx.get(idx) || [] : [];
      const playable = acts.length > 0;
      handContainer.appendChild(
        buildCardElement({
          meta: cardMeta,
          context: "hand",
          isEnergyMode,
          interactive: playable,
          muted: match.is_human_turn && !playable,
          footerLeft: cardMeta.card_type === "clutter" ? "Unplayable" : `Card #${idx + 1}`,
          footerRight: playable
            ? acts.length > 1
              ? "Play (Pick Ally)"
              : "Play"
            : isEnergyMode
              ? `Need ${cardMeta.play_cost}E`
              : "",
          onClick: playable ? () => handlers.onPlayHandCard(cardMeta, acts) : null,
        }),
      );
    });
  }
}

function renderEventLog(match) {
  const list = document.getElementById("event-log-list");
  const badge = document.getElementById("log-badge");
  badge.textContent = String(match.event_log.length);
  list.replaceChildren();

  const newCount = match.new_events ? match.new_events.length : 0;
  const total = match.event_log.length;
  const newStart = Math.max(0, total - newCount);

  match.event_log.forEach((line, idx) => {
    const li = document.createElement("li");
    li.textContent = line;
    if (line.includes(" ADV]")) li.classList.add("log-adv");
    if (idx >= newStart && newCount > 0) li.classList.add("log-new");
    list.appendChild(li);
  });

  list.scrollTop = list.scrollHeight;
}

function renderEndModal(match, handlers) {
  const modal = document.getElementById("end-modal");
  if (match.status === "ongoing") {
    modal.classList.add("hidden");
    return;
  }

  modal.classList.remove("hidden");
  const badge = document.getElementById("end-badge");
  const title = document.getElementById("end-title");
  const subtitle = document.getElementById("end-subtitle");
  const statsGrid = document.getElementById("end-stats");
  const replayCmd = document.getElementById("end-replay-cmd");

  const won = match.status === "victory";
  badge.className = `end-badge ${won ? "victory" : "defeat"}`;
  badge.textContent = won ? "Victory" : "Defeat";
  title.textContent = won ? `${match.adversary.name} Defeated` : "Team Overwhelmed";
  subtitle.textContent = `Ended in Round ${match.round_num} (${match.end_reason.replaceAll("_", " ")}).`;

  statsGrid.replaceChildren();
  const statItems = [
    ["Damage Dealt", match.stats.damage_dealt_total],
    ["Damage Blocked", match.stats.damage_blocked_total],
    ["Team Healed", match.stats.healing_done_total],
    ["Assists Given", match.stats.assists_given],
    ["Cards Bought", match.stats.cards_acquired_total],
    ["Synergies Fired", match.stats.ally_triggers_total],
  ];
  for (const [label, val] of statItems) {
    const box = el("div", "end-stat");
    box.appendChild(el("div", "end-stat-label", label));
    box.appendChild(el("div", "end-stat-val", String(val)));
    statsGrid.appendChild(box);
  }

  replayCmd.textContent = match.cli_replay_cmd;

  document.getElementById("btn-end-restart").onclick = () => handlers.onRestart();
  document.getElementById("btn-end-new").onclick = () => handlers.onOpenSetup();
}
