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
export function buildCardElement(opts) {
  const {
    meta,
    context,
    isEnergyMode,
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
    badges.appendChild(el("span", "type-chip", "Clutter"));
  }
  titleWrap.appendChild(badges);
  top.appendChild(titleWrap);

  if (context === "market") {
    const costOrb = el("span", "cost-orb", `${meta.cost}`);
    costOrb.title = `Buy cost: ${meta.cost} Trade`;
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
    body.appendChild(el("div", "card-primary", meta.primary_text));
  } else if (meta.card_type === "clutter") {
    body.appendChild(el("div", "card-scrap", "Unplayable clutter (scrap to thin)"));
  }

  if (meta.ally_text) {
    const prefix = allyTriggered ? "Synergy Active: " : "Synergy: ";
    body.appendChild(
      el("div", `card-ally${allyTriggered ? " triggered" : ""}`, `${prefix}${meta.ally_text}`),
    );
  }

  if (meta.scrap_text) {
    body.appendChild(el("div", "card-scrap", `Scrap: ${meta.scrap_text}`));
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
