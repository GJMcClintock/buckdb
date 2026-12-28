import AppKit
import Foundation
import QuickLookUI

/// Quick Look preview controller for Parquet files and DuckDB databases.
///
/// The extension delegates all SQL work to the `buckdb` CLI (built from the
/// `cli` package) and renders a plain-text report in a scrollable NSTextView.
final class PreviewProvider: NSViewController, QLPreviewingController {
    private var textView: NSTextView?

    override func loadView() {
        let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 760, height: 560))
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = true
        scroll.autohidesScrollers = true

        let text = NSTextView(frame: scroll.bounds)
        text.isEditable = false
        text.isSelectable = true
        text.isRichText = false
        text.font = NSFont.monospacedSystemFont(ofSize: 12, weight: .regular)
        text.textContainerInset = NSSize(width: 12, height: 12)
        text.autoresizingMask = [.width, .height]
        text.isHorizontallyResizable = true
        text.textContainer?.widthTracksTextView = false
        text.textContainer?.containerSize = NSSize(width: CGFloat.greatestFiniteMagnitude, height: CGFloat.greatestFiniteMagnitude)
        scroll.documentView = text

        self.view = scroll
        self.textView = text
    }

    func preparePreviewOfFile(at url: URL, completionHandler handler: @escaping (Error?) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            let report = BuckDBPreview.render(fileURL: url)
            DispatchQueue.main.async {
                self.loadViewIfNeeded()
                self.textView?.string = report
                handler(nil)
            }
        }
    }
}

struct BuckDBPreview {
    static let maxParquetRows = 1000
    static let maxDuckDBRows = 100

    static func render(fileURL: URL) -> String {
        let ext = fileURL.pathExtension.lowercased()
        let size = (try? FileManager.default.attributesOfItem(atPath: fileURL.path)[.size] as? NSNumber)?.int64Value ?? 0
        let sizeText = ByteCountFormatter.string(fromByteCount: size, countStyle: .file)
        let header = "BuckDB Quick Look — \(fileURL.lastPathComponent) (\(sizeText))\n\(fileURL.path)\n\n"

        guard let cli = findBuckDB() else {
            return header + """
            buckdb CLI not found.

            Build it from the buckdb checkout:
                blood build cli --release -o buckdb

            Then put `buckdb` on PATH, next to the host app in
            Contents/Resources/buckdb, or set BUCKDB_BIN to its full path.
            """
        }

        do {
            if ext == "parquet" {
                return header + (try renderParquet(cli: cli, path: fileURL.path))
            }
            if ext == "duckdb" || ext == "ddb" || ext == "db" {
                return header + (try renderDuckDB(cli: cli, path: fileURL.path))
            }
            return header + "Unsupported file type: .\(ext)"
        } catch {
            return header + "Preview failed: \(error.localizedDescription)"
        }
    }

    static func renderParquet(cli: String, path: String) throws -> String {
        let lit = sqlStringLiteral(path)
        let source = "read_parquet(\(lit))"
        var out = ""

        let countCSV = try runSQL(cli: cli, sql: "SELECT count(*) AS row_count FROM \(source)")
        let countRows = parseCSV(countCSV)
        let rows = countRows.count > 1 ? countRows[1].first ?? "?" : "?"
        out += "Parquet file\n────────────\nRows: \(rows)\n\n"

        out += "Columns and types\n─────────────────\n"
        out += try runSQL(cli: cli, sql: "DESCRIBE SELECT * FROM \(source)")
        out += "\n"

        out += "First \(maxParquetRows) rows\n──────────────────────\n"
        out += try runSQL(cli: cli, sql: "SELECT * FROM \(source) LIMIT \(maxParquetRows)")
        return out
    }

    static func renderDuckDB(cli: String, path: String) throws -> String {
        var out = ""
        let tablesCSV = try runSQL(cli: cli, dbPath: path, sql: "SHOW TABLES")
        let tableRows = parseCSV(tablesCSV)
        let tables = tableRows.dropFirst().compactMap { $0.first?.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }

        if tables.isEmpty {
            return "DuckDB database\n───────────────\nNo tables found.\n"
        }

        // One query computes every table's row count.
        let countSQL = tables.enumerated().map { index, table -> String in
            let nameLit = sqlStringLiteral(table)
            let ident = sqlIdentifier(table)
            if index == 0 {
                return "SELECT \(nameLit) AS table_name, count(*) AS row_count FROM \(ident)"
            }
            return "UNION ALL SELECT \(nameLit) AS table_name, count(*) AS row_count FROM \(ident)"
        }.joined(separator: "\n")

        out += "DuckDB database (\(tables.count) table\(tables.count == 1 ? "" : "s"))\n"
        out += "──────────────────────────────\n"
        out += try runSQL(cli: cli, dbPath: path, sql: countSQL)
        out += "\n"

        for table in tables {
            out += "\nTable: \(table)\n"
            out += String(repeating: "─", count: max(7, table.count + 7)) + "\n"
            out += "Columns\n"
            out += (try? runSQL(cli: cli, dbPath: path, sql: "DESCRIBE \(sqlIdentifier(table))")) ?? "(could not describe table)\n"
            out += "\nFirst \(maxDuckDBRows) rows\n"
            out += (try? runSQL(cli: cli, dbPath: path, sql: "SELECT * FROM \(sqlIdentifier(table)) LIMIT \(maxDuckDBRows)")) ?? "(could not read rows)\n"
        }
        return out
    }

    static func findBuckDB() -> String? {
        var candidates: [String] = []
        let env = ProcessInfo.processInfo.environment
        if let explicit = env["BUCKDB_BIN"], !explicit.isEmpty {
            candidates.append(explicit)
        }

        // Host app: Host.app/Contents/PlugIns/Ext.appex -> Host.app/Contents/Resources/buckdb
        let appex = Bundle.main.bundleURL
        let contents = appex.deletingLastPathComponent().deletingLastPathComponent()
        candidates.append(contents.appendingPathComponent("Resources/buckdb").path)
        candidates.append(contents.appendingPathComponent("MacOS/buckdb").path)
        candidates.append(contents.deletingLastPathComponent().appendingPathComponent("Resources/buckdb").path)

        let home = NSHomeDirectory()
        candidates.append(contentsOf: [
            "/opt/homebrew/bin/buckdb",
            "/usr/local/bin/buckdb",
            "/usr/bin/buckdb",
            "\(home)/.local/bin/buckdb",
            "\(home)/.local/bin/bloodduck-bin",
            "\(home)/.blood/bin/buckdb",
        ])

        let pathValue = env["PATH"] ?? "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"
        let names = ["buckdb", "bloodduck-bin", "bloodduck"]
        for dir in pathValue.split(separator: ":") {
            for name in names {
                candidates.append(URL(fileURLWithPath: String(dir)).appendingPathComponent(name).path)
            }
        }

        let fm = FileManager.default
        for path in candidates where !path.isEmpty {
            if fm.isExecutableFile(atPath: path) {
                return path
            }
        }
        return nil
    }

    static func runSQL(cli: String, dbPath: String? = nil, sql: String) throws -> String {
        var args = ["-csv", "-no-agent"]
        if let dbPath {
            args.append("-readonly")
            args.append(dbPath)
        }
        args.append("-c")
        args.append(sql)

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: cli)
        proc.arguments = args
        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe
        try proc.run()

        let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
        let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
        proc.waitUntilExit()

        let stdout = String(data: outData, encoding: .utf8) ?? ""
        let stderr = String(data: errData, encoding: .utf8) ?? ""
        if proc.terminationStatus != 0 {
            let detail = stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            throw PreviewError.commandFailed(status: proc.terminationStatus, detail: detail)
        }
        return stdout
    }

    static func sqlStringLiteral(_ value: String) -> String {
        "'" + value.replacingOccurrences(of: "'", with: "''") + "'"
    }

    static func sqlIdentifier(_ value: String) -> String {
        "\"" + value.replacingOccurrences(of: "\"", with: "\"\"") + "\""
    }

    /// Small RFC 4180 parser, enough to read buckdb's `-csv` output.
    static func parseCSV(_ text: String) -> [[String]] {
        var rows: [[String]] = []
        var row: [String] = []
        var field = ""
        var inQuotes = false
        var i = text.startIndex
        while i < text.endIndex {
            let ch = text[i]
            if inQuotes {
                if ch == "\"" {
                    let next = text.index(after: i)
                    if next < text.endIndex && text[next] == "\"" {
                        field.append("\"")
                        i = next
                    } else {
                        inQuotes = false
                    }
                } else {
                    field.append(ch)
                }
            } else if ch == "\"" {
                inQuotes = true
            } else if ch == "," {
                row.append(field)
                field = ""
            } else if ch == "\n" || ch == "\r" {
                row.append(field)
                field = ""
                rows.append(row)
                row = []
                if ch == "\r" {
                    let next = text.index(after: i)
                    if next < text.endIndex && text[next] == "\n" {
                        i = next
                    }
                }
            } else {
                field.append(ch)
            }
            i = text.index(after: i)
        }
        if !field.isEmpty || !row.isEmpty {
            row.append(field)
            rows.append(row)
        }
        return rows
    }
}

enum PreviewError: LocalizedError {
    case commandFailed(status: Int32, detail: String)

    var errorDescription: String? {
        switch self {
        case .commandFailed(let status, let detail):
            return detail.isEmpty ? "buckdb exited with status \(status)" : detail
        }
    }
}
