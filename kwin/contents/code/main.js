const appId = "io.github.local.EmojiPanel";
const path = "/io/github/local/EmojiPanel";
let serial = 0;
let state = null;
let panelPid = 0;

function send(position, method, ...args) {
    if (position.owner) {
        callDBus(position.owner, path, appId, method, position.token, ...args);
    }
}

function validTarget(window) {
    return window && (window.normalWindow || window.dialog) && window.wantsInput &&
           !window.deleted && !window.minimized && (!panelPid || Number(window.pid) !== panelPid);
}

function checkFocus(position) {
    if (state !== position || !position.request) {
        return;
    }
    const request = position.request;
    position.request = "";
    send(position, "FocusReady", request,
         Boolean(validTarget(position.target) && workspace.activeWindow === position.target));
}

function attachPanel(position, window) {
    if (state !== position || position.panel || !position.pid || !window || Number(window.pid) !== position.pid) {
        return;
    }
    position.panel = window;
    if (position.keyboard && window.wantsInput &&
            (workspace.activeWindow === position.target || !workspace.activeWindow)) {
        workspace.activeWindow = window;
    }
}

workspace.windowAdded.connect(window => {
    if (state) {
        attachPanel(state, window);
    }
});

workspace.windowRemoved.connect(window => {
    if (!state) {
        return;
    }
    if (window === state.panel) {
        state = null;
    } else if (window === state.target) {
        state.target = null;
        checkFocus(state);
    }
});

workspace.windowActivated.connect(window => {
    const position = state;
    if (!position || window === position.panel || (window && position.pid && Number(window.pid) === position.pid)) {
        return;
    }
    if (window && position.target && window !== position.target) {
        position.target = null;
        if (!position.dismissing) {
            position.dismissing = true;
            send(position, "Dismiss");
        }
    }
    if (window) {
        checkFocus(position);
    }
});

function openPanel(keyboard) {
    if (state) {
        if (state.dismissing) {
            return;
        }
        if (keyboard && state.panel) {
            const position = state;
            send(position, "Keyboard");
            if (position.panel.wantsInput && workspace.activeWindow === position.target) {
                workspace.activeWindow = position.panel;
            }
        } else {
            state.dismissing = true;
            send(state, "Dismiss");
            if (!state.panel) {
                state = null;
            }
        }
        return;
    }
    const active = workspace.activeWindow;
    const target = validTarget(active) ? active : null;
    const token = Date.now().toString(36) + "-" + (++serial).toString(36);
    const position = {token, target, panel: null, pid: 0, owner: "", request: "", keyboard: true, dismissing: false};
    state = position;
    callDBus(appId, path, appId, "Open", token, target ? String(target.resourceClass) : "",
         target ? String(target.desktopFileName) : "",
         target && target.output ? target.output.name : "",
         Boolean(target), position.keyboard, (pid, owner) => {
             position.owner = String(owner);
             if (state !== position || position.dismissing) {
                 send(position, "Dismiss");
                 return;
             }
             panelPid = position.pid = Number(pid);
             for (const window of workspace.windowList()) {
                 attachPanel(position, window);
             }
         });
}

registerShortcut("Local Emoji Panel", "pgm emoji picker — Aç/Kapat", "Meta+.", () => openPanel(false));
registerShortcut("Local Emoji Panel Keyboard", "pgm emoji picker — Aramaya Odaklan", "Meta+Shift+Space", () => openPanel(true));

// This action has no key binding. The panel invokes it over the KGlobalAccel D-Bus API.
registerShortcut("Local Emoji Panel Focus", "pgm emoji picker — Hedefi Doğrula", "", () => {
    const position = state;
    if (!position) {
        return;
    }
    send(position, "PendingFocus", request => {
        if (state !== position || !request || (position.dismissing && !request.startsWith("close:"))) {
            return;
        }
        position.request = request;
        if (validTarget(position.target) && workspace.activeWindow === position.panel && position.panel) {
            workspace.activeWindow = position.target;
            if (workspace.activeWindow === position.panel || !workspace.activeWindow) {
                // XWayland activation can complete asynchronously.
                return;
            }
        }
        checkFocus(position);
    });
});
