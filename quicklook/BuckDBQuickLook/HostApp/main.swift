import AppKit

final class AppDelegate: NSObject, NSApplicationDelegate {
    var window: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 560, height: 170),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        window.title = "BuckDB Quick Look"
        window.center()

        let label = NSTextField(
            wrappingLabelWithString: """
            BuckDB Quick Look extension is installed.

            Select a .parquet or .duckdb file in Finder and press Space.
            If buckdb is not on PATH, set BUCKDB_BIN or copy buckdb into
            BuckDBQuickLook.app/Contents/Resources/buckdb.
            """
        )
        label.frame = NSRect(x: 24, y: 24, width: 512, height: 120)
        window.contentView?.addSubview(label)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        self.window = window
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
