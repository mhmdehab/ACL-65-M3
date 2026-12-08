export function template(v) {
const {s, slots, modes, empty, nameA, nameB, modeName, trigBorder, trigBg, sendBg, sendCursor} = v; const open = s.open;
return `

<div class="race-composer" style="box-sizing: border-box; padding: 0; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 14px; font-family: 'Titillium Web', system-ui, sans-serif; color: #f4f4f5">

  <div style="position: relative; width: 100%; max-width: 760px">
    ${s.open ? `
      <div class="pop" role="dialog" aria-label="Race setup" style="position: absolute; z-index: 4; left: 0; bottom: calc(100% + 12px); width: 100%; max-width: 430px; box-sizing: border-box; padding: 18px; background: #2d2f33; border: 1px solid #45474d; border-radius: 16px 40px 16px 16px; display: flex; flex-direction: column; gap: 12px">
        <div style="display: flex; align-items: center; justify-content: space-between">
          <span style="font-size: 18px; font-weight: 700">Race setup</span>
          <button type="button" data-action="swap" class="hov" style="height: 44px; margin-right: 16px; padding: 0 14px; border-radius: 10px; border: 1px solid #45474d; background: transparent; color: #f4f4f5; font-family: inherit; font-size: 14px; cursor: pointer">Swap A and B</button>
        </div>
        ${slots.map(d => `
          <div style="position: relative; display: flex; flex-direction: column">
            <button type="button" class="hov" aria-label="${d.label}" aria-expanded="${d.open}" data-slot="${d.letter.toLowerCase()}" style="display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 6px 14px 6px 8px; text-align: left; background: #222326; border: 1px solid ${d.border}; border-radius: 12px; color: #f4f4f5; font-family: inherit; cursor: pointer">
              <span style="flex-shrink: 0; width: 40px; height: 40px; border-radius: 9px; background: ${d.badgeBg}; color: ${d.badgeFg}; font-size: 16px; font-weight: 700; display: flex; align-items: center; justify-content: center">${d.letter}</span>
              <span style="flex-grow: 1; min-width: 0">
                <span style="display: block; font-size: 16px; font-weight: 600">${d.name}</span>
              </span>
              <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#c9cbd0" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="${d.chevron}"></path></svg>
            </button>
            ${d.open ? `
              <div role="group" aria-label="${d.label}" class="drop" style="position: absolute; z-index: 5; top: calc(100% + 6px); left: 0; right: 0; display: flex; flex-direction: column; gap: 2px; padding: 6px; background: #18191b; border: 1px solid #45474d; border-radius: 12px">
                ${d.options.map(o => `
                  <button type="button" aria-pressed="${o.on}" data-pick="${o.id}" data-target="${d.letter.toLowerCase()}" style="display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 44px; padding: 0 12px; border: 0; border-radius: 8px; background: ${o.bg}; color: #f4f4f5; font-family: inherit; font-size: 15px; font-weight: 600; text-align: left; cursor: pointer">
                    <span>${o.name}</span>
                    <span style="font-size: 13px; font-weight: 400; color: #b4b6bb">${o.tag}</span>
                  </button>
                `).join('')}
              </div>
            ` : ''}
          </div>
        `).join('')}
        <div style="font-size: 14px; font-weight: 600; color: #c9cbd0; margin-top: 4px">Prompting</div>
        <div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px">
          ${modes.map(p => `
            <button type="button" aria-pressed="${p.on}" data-mode="${p.id}" style="text-align: left; padding: 10px 12px; min-height: 66px; border-radius: 12px; border: 2px solid ${p.border}; background: ${p.bg}; color: #f4f4f5; font-family: inherit; cursor: pointer">
              <span style="display: block; font-size: 15px; font-weight: 700">${p.name}</span>
              <span style="display: block; font-size: 13px; color: #b4b6bb">${p.note}</span>
            </button>
          `).join('')}
        </div>
      </div>
    ` : ''}

    <div class="box" style="box-sizing: border-box; width: 100%; background: #27282b; border: 1px solid #3a3c41; border-radius: 28px; padding: 18px 12px 12px; display: flex; flex-direction: column; gap: 10px">
      <textarea aria-label="Your question" rows="1"   placeholder="Ask about drivers, teams, races..." style="box-sizing: border-box; width: 100%; padding: 0 12px; resize: none; border: 0; outline: none; background: transparent; color: #f4f4f5; font-family: inherit; font-size: 18px; line-height: 1.5"></textarea>
      <div style="display: flex; align-items: center; gap: 10px">
        <button type="button" aria-label="Race setup" aria-expanded="${open}" data-action="toggle" style="position: relative; z-index: 3; flex-shrink: 0; width: 44px; height: 44px; padding: 0; border-radius: 22px; border: 1px solid ${trigBorder}; background: ${trigBg}; cursor: pointer; display: flex; align-items: center; justify-content: center">
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"></path><circle cx="16" cy="7" r="2"></circle><circle cx="10" cy="17" r="2"></circle></svg>
        </button>
        <button type="button" class="hov" data-action="toggle" aria-label="Race setup summary" aria-expanded="${s.open}" style="min-width: 0; min-height: 44px; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 4px 14px; border-radius: 22px; border: 1px solid #3a3c41; background: #202124; color: #f4f4f5; font-family: inherit; font-size: 14px; font-weight: 600; cursor: pointer">
          <span style="display: flex; align-items: center; gap: 6px"><span style="width: 8px; height: 8px; border-radius: 4px; background: #ff2d2d"></span>${nameA}</span>
          <span style="font-style: italic; color: #a6a8ad">vs</span>
          <span style="display: flex; align-items: center; gap: 6px"><span style="width: 8px; height: 8px; border-radius: 4px; background: #f4f4f5"></span>${nameB}</span>
          <span style="color: #a6a8ad">· ${modeName}</span>
        </button>
        <div style="flex-grow: 1"></div>
        <button type="button" aria-label="Send" ${empty ? "disabled" : ""} data-action="send" style="flex-shrink: 0; width: 48px; height: 48px; border: 0; padding: 0; border-radius: 24px; background: ${sendBg}; cursor: ${sendCursor}; display: flex; align-items: center; justify-content: center">
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"></path></svg>
        </button>
      </div>
    </div>
  </div>
</div>
`;
}
