/** Reusable tactile card DOM builders driven strictly by CardMetadataView + legal actions. */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

/**
 * Render a tabletop card for market, hand, or in-play zones.
 *
 * @param {object} opts
 * @param {object} opts.meta - CardMetadataView from catalog
 * @param {'market'|'hand'|'in_play'} opts.context
 * @param {boolean} opts.isEnergyMode
 * @param {boolean} [opts.allyTriggered]
 * @param {boolean} [opts.interactive]
 * @param {boolean} [opts.muted]
 * @param {string} [opts.footerLeft]
 * @param {string} [opts.footerRight]
 * @param {string} [opts.scrapButtonLabel]
 * @param {Function} [opts.onClick]
 * @param {Function} [opts.onScrap]
 */
function formatHeistText(text, isHeistTheme) {
  if (!isHeistTheme || !text) return text;
  return text
    .replaceAll("PoolTrade", "Shared Stash")
    .replaceAll("TeamHP", "Crew Cover")
    .replaceAll("Trade", "Cash")
    .replaceAll("Combat", "Progress")
    .replaceAll("Threat", "Heat");
}

function titleCase(str) {
  if (!str) return "";
  return str.charAt(0).toUpperCase() + str.slice(1);
}

export function buildCardElement(opts) {
  const {
    meta,
    context,
    isEnergyMode,
    activePhaseId = "",
    isHeistTheme = false,
    allyTriggered = false,
    interactive = false,
    muted = false,
    footerLeft = "",
    footerRight = "",
    scrapButtonLabel = "",
    giftButtonLabel = "",
    onClick = null,
    onScrap = null,
    onGift = null,
  } = opts;

  const isButtonRoot = interactive && !onScrap && !onGift;
  const root = document.createElement(isButtonRoot ? "button" : "div");
  if (isButtonRoot) root.type = "button";

  const classes = ["game-card"];
  if (interactive) classes.push("interactive");
  if (muted) classes.push(context === "market" ? "unaffordable" : "unplayable");
  if (allyTriggered) classes.push("synergy-lit");
  root.className = classes.join(" ");

  if (interactive && onClick) {
    root.addEventListener("click", onClick);
  }

  // Top header: title, faction/type badges, and cost or energy orb
  const top = el("div", "card-top");
  const titleWrap = el("div", "card-title-wrap");
  titleWrap.appendChild(el("div", "card-name", meta.name));

  const badges = el("div", "card-badges");
  badges.appendChild(el("span", `faction-chip fac-${meta.faction}`, meta.faction));
  if (meta.card_type === "outpost") {
    badges.appendChild(el("span", "type-chip", `Outpost ${meta.defense}`));
  } else if (meta.card_type === "base") {
    badges.appendChild(el("span", "type-chip", `Base ${meta.defense}`));
  } else if (meta.card_type === "clutter") {
    badges.appendChild(el("span", "type-chip", isHeistTheme ? "Loose End" : "Clutter"));
  }
  titleWrap.appendChild(badges);
  top.appendChild(titleWrap);

  if (context === "market") {
    const costOrb = el("span", "cost-orb", `${meta.cost}`);
    costOrb.title = `Buy cost: ${meta.cost} ${isHeistTheme ? "Cash" : "Trade"}`;
    top.appendChild(costOrb);
  } else if (isEnergyMode && context === "hand" && meta.card_type !== "clutter") {
    const energyOrb = el("span", "energy-orb", `${meta.play_cost}E`);
    energyOrb.title = `Play cost: ${meta.play_cost} Energy`;
    top.appendChild(energyOrb);
  }
  root.appendChild(top);

  // Body effects
  const body = el("div", "card-body");
  if (meta.primary_text) {
    body.appendChild(el("div", "card-primary", formatHeistText(meta.primary_text, isHeistTheme)));
  } else if (meta.card_type === "clutter") {
    body.appendChild(
      el(
        "div",
        "card-scrap",
        isHeistTheme
          ? "Unplayable loose end (burn or scrap to clear)"
          : "Unplayable clutter (scrap to thin)",
      ),
    );
  }

  if (meta.phase_texts && Object.keys(meta.phase_texts).length > 0) {
    for (const [phaseId, effText] of Object.entries(meta.phase_texts)) {
      const isNow = Boolean(activePhaseId && phaseId === activePhaseId);
      const line = `${titleCase(phaseId)}: ${formatHeistText(effText, isHeistTheme)}`;
      body.appendChild(
        el("div", `card-phase-bonus${isNow ? " active-phase" : ""}`, isNow ? `Active • ${line}` : line),
      );
    }
  }

  if (meta.ally_text) {
    const prefix = allyTriggered ? "Synergy Active: " : "Synergy: ";
    body.appendChild(
      el(
        "div",
        `card-ally${allyTriggered ? " triggered" : ""}`,
        `${prefix}${formatHeistText(meta.ally_text, isHeistTheme)}`,
      ),
    );
  }

  if (meta.scrap_text) {
    body.appendChild(
      el("div", "card-scrap", `Scrap: ${formatHeistText(meta.scrap_text, isHeistTheme)}`),
    );
  }
  root.appendChild(body);

  // Footer
  if (footerLeft || footerRight || onScrap || onGift) {
    const footer = el("div", "card-footer");
    footer.appendChild(el("span", "", footerLeft));
    if (onScrap) {
      const scrapBtn = el("button", "btn btn-danger-soft", scrapButtonLabel || "Scrap");
      scrapBtn.type = "button";
      scrapBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        onScrap();
      });
      footer.appendChild(scrapBtn);
    } else if (onGift) {
      const rightGroup = el("span", "card-badges");
      if (footerRight) {
        rightGroup.appendChild(el("span", interactive ? "buy-cta" : "", footerRight));
      }
      const giftBtn = el("button", "btn btn-gift-soft", giftButtonLabel || "Gift");
      giftBtn.type = "button";
      giftBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        onGift();
      });
      rightGroup.appendChild(giftBtn);
      footer.appendChild(rightGroup);
    } else if (footerRight) {
      footer.appendChild(el("span", interactive ? "buy-cta" : "", footerRight));
    }
    root.appendChild(footer);
  }

  return root;
}
