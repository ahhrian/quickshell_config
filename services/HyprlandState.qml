pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    property var snapshot: ({ monitors: [], workspaces: [], clients: [] })
    readonly property var monitors: snapshot.monitors
    readonly property var workspaces: snapshot.workspaces
    readonly property var clients: snapshot.clients
    property bool ready: false
    property bool refreshPending: false

    // Quickshell 0.3.2's public refresh calls cannot create missing workspace
    // objects and can suppress its initial discovery query. Use a complete
    // JSON snapshot for the bar, and retain events only as refresh triggers.
    function scheduleRefresh() {
        refreshPending = true;
        if (!query.running && !refreshTimer.running)
            refreshTimer.start();
    }

    Component.onCompleted: scheduleRefresh()

    Timer {
        id: refreshTimer
        interval: 50
        onTriggered: {
            if (!query.running) {
                root.refreshPending = false;
                query.running = true;
            }
        }
    }

    Process {
        id: query
        command: ["python3", decodeURIComponent(Qt.resolvedUrl("scripts/hyprland-state.py").toString().replace("file://", ""))]

        stdout: StdioCollector {
            onStreamFinished: {
                if (!text.trim())
                    return;
                try {
                    const result = JSON.parse(text);
                    if (!Array.isArray(result.monitors) || !Array.isArray(result.workspaces)
                            || !Array.isArray(result.clients))
                        throw new Error("Incomplete Hyprland snapshot");
                    root.snapshot = result;
                    root.ready = true;
                } catch (error) {
                    console.warn("Unable to read Hyprland workspace state:", error);
                }
            }
        }

        onExited: function(exitCode, exitStatus) {
            // Keep events received during a query: native refresh methods
            // silently drop overlapping requests.
            if (exitCode !== 0) {
                console.warn("Hyprland workspace query failed:", exitCode);
                retryTimer.restart();
            } else {
                retryTimer.stop();
                if (root.refreshPending)
                    root.scheduleRefresh();
            }
        }
    }

    Timer {
        id: retryTimer
        interval: 1000
        onTriggered: root.scheduleRefresh()
    }

    Connections {
        target: Hyprland

        function onRawEvent(event) {
            if (["configreloaded", "fullscreen", "workspace", "workspacev2",
                 "focusedmon", "focusedmonv2", "activespecial", "activespecialv2",
                 "createworkspacev2", "destroyworkspacev2", "renameworkspace",
                 "changeworkspaceid", "moveworkspacev2", "monitoraddedv2",
                 "monitorremoved", "openwindow", "closewindow", "movewindowv2",
                 "activewindowv2", "windowtitlev2", "urgent"].indexOf(event.name) !== -1)
                root.scheduleRefresh();
        }
    }
}
