/*
 * LMS AI chat widget. Works on any site, with no framework.
 *
 *   <script src="https://YOUR-CHAT-SERVER/widget.js"></script>
 *   <script>LmsChat.init({ user: "home1" });</script>
 *
 * LmsChat.open() / close() / toggle() / ask("question") / destroy()
 *
 * "user" picks a demo account. Production must pass a signed token instead.
 */
(() => {
  if (window.LmsChat) return;
  const base = new URL(document.currentScript.src).origin;
  const css = `
    :host { all: initial; }
    button {
      position: fixed; right: 24px; bottom: 24px; z-index: 2147483000;
      display: flex; align-items: center; gap: 10px;
      height: 52px; padding: 0 20px 0 16px; border: 0; border-radius: 26px;
      background: #14508c; color: #fff; cursor: pointer;
      font: 600 15px "Be Vietnam Pro", "Segoe UI", system-ui, sans-serif;
      box-shadow: 0 6px 20px #0d203640;
    }
    button:hover { background: #0d3b6a; }
    button:focus-visible { outline: 3px solid #fff; box-shadow: 0 0 0 6px #14508c; }
    iframe {
      position: fixed; right: 24px; bottom: 24px; z-index: 2147483001;
      width: 410px; height: min(680px, calc(100dvh - 48px));
      border: 1px solid #cfdae5; border-radius: 16px; background: #fff;
      box-shadow: 0 16px 48px #0d203638;
      transition: opacity .16s ease-out, transform .16s ease-out, width .2s ease-out;
    }
    iframe.large { width: min(860px, calc(100vw - 48px)); height: calc(100dvh - 48px); }
    iframe.closed { visibility: hidden; opacity: 0; transform: translateY(10px); }
    :host(.left) button, :host(.left) iframe { right: auto; left: 24px; }
    [hidden] { display: none; }
    @media (max-width: 640px) {
      button { right: 16px; bottom: calc(16px + env(safe-area-inset-bottom)); }
      :host(.left) button { left: 16px; }
      iframe, iframe.large, :host(.left) iframe {
        inset: 0; width: 100%; height: 100dvh; border: 0; border-radius: 0;
      }
    }
    @media (prefers-reduced-motion: reduce) { iframe { transition: none; } }
  `;
  let host, button, frame, options, question;
  let ready = false;

  const send = (message) => frame.contentWindow.postMessage(message, base);
  function flush() {
    if (!ready) return;
    if (question) send({ type: "lms-chat:ask", question });
    else send({ type: "lms-chat:focus" });
    question = undefined;
  }
  function receive(event) {
    if (!frame || event.source !== frame.contentWindow || event.origin !== base)
      return;
    const type = event.data && event.data.type;
    if (type === "lms-chat:ready") {
      ready = true;
      if (!frame.classList.contains("closed")) flush();
    } else if (type === "lms-chat:close") api.close();
    else if (type === "lms-chat:expand") frame.classList.add("large");
    else if (type === "lms-chat:shrink") frame.classList.remove("large");
  }

  const api = {
    init({ user, position = "right", label = "Hỏi LMS AI" } = {}) {
      if (!user) throw new Error("LmsChat.init needs a user.");
      api.destroy();
      options = { user };
      host = document.createElement("div");
      if (position === "left") host.className = "left";
      const root = host.attachShadow({ mode: "open" });
      const style = document.createElement("style");
      style.textContent = css;
      button = document.createElement("button");
      button.type = "button";
      button.innerHTML =
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 8h8M8 12h5"/></svg>';
      button.append(label);
      button.onclick = api.open;
      root.append(style, button);
      document.body.append(host);
      window.addEventListener("message", receive);
    },
    open() {
      if (!host) throw new Error("Call LmsChat.init first.");
      // The chat loads on first use, so it does not slow the host page down.
      if (!frame) {
        frame = document.createElement("iframe");
        frame.title = "Trợ lý LMS AI";
        frame.allow = "clipboard-write";
        frame.src =
          base +
          "/embed.html?widget=1&user=" +
          encodeURIComponent(options.user);
        host.shadowRoot.append(frame);
      }
      frame.classList.remove("closed");
      button.hidden = true;
      flush();
    },
    close() {
      if (!frame || frame.classList.contains("closed")) return;
      frame.classList.add("closed");
      button.hidden = false;
      button.focus({ preventScroll: true });
    },
    toggle() {
      if (frame && !frame.classList.contains("closed")) api.close();
      else api.open();
    },
    ask(text) {
      question = String(text);
      api.open();
    },
    destroy() {
      window.removeEventListener("message", receive);
      if (host) host.remove();
      host = button = frame = options = question = undefined;
      ready = false;
    },
  };
  window.LmsChat = api;
})();
