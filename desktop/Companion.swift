import AppKit
import Foundation
import QuartzCore

struct Signal: Decodable {
  let avatar: String
  let state: String
  let unread: Bool
}

let options = CommandLine.arguments
let base = options.count > 1 ? options[1] : "http://127.0.0.1:8765"
let server = URL(string: base)!
let port = server.port ?? 0
guard server.host == "127.0.0.1", server.scheme == "http", port > 0, port <= 65535
else { exit(2) }
let resourceRoot = URL(fileURLWithPath: options[0]).standardizedFileURL
  .deletingLastPathComponent().deletingLastPathComponent()
let artPath = resourceRoot.appendingPathComponent("web/dist/art")

// The project launcher and the standalone app have separate libraries. Resolve the
// matching host from this executable, never from a browser URL or a display name.
func workbench() -> Bundle? {
  var parent = resourceRoot
  while parent.path != "/" {
    if parent.pathExtension == "app", let app = Bundle(url: parent),
      app.bundleIdentifier == "local.pilo.standalone"
    {
      return app
    }
    parent.deleteLastPathComponent()
  }
  let project = resourceRoot.appendingPathComponent("Pilo.app")
  guard let app = Bundle(url: project), app.bundleIdentifier == "local.pilo.standalone.dev"
  else { return nil }
  return app
}
let states: [String: String] = [
  "idle": "我在呢", "listening": "在听", "thinking": "正在想", "working": "认真整理中",
  "success": "好啦", "sleeping": "晚安", "waiting": "有一条新消息", "error": "再试一次？",
]
let poses: [String: String] = [
  "listening": "listening", "thinking": "thinking", "working": "working",
  "success": "success", "sleeping": "sitting", "waiting": "attentive", "error": "checking",
]
let wideLooks = Set([
  "ink", "ink-listen", "ink-read", "cloud",
  "cafe", "cat", "sprout", "baker", "snow", "artist",
  "post", "berry", "whale", "firefly", "sleuth", "bamboo", "photo", "fox", "music", "kite",
])
let looks = wideLooks.union(["greeting", "sitting", "glasses", "reading", "scarf", "classic"])

final class TouchView: NSView {
  var start = NSPoint.zero
  var initial = NSPoint.zero
  var hover = false
  private var dragged = false
  var onHover: ((Bool) -> Void)?
  var onClick: (() -> Void)?
  var onDragEnd: (() -> Void)?
  var tracking: NSTrackingArea?
  override var acceptsFirstResponder: Bool { true }
  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
  override func hitTest(_ point: NSPoint) -> NSView? { return bounds.contains(point) ? self : nil }
  override func mouseDown(with event: NSEvent) {
    begin(at: NSEvent.mouseLocation)
  }
  override func mouseDragged(with event: NSEvent) { move(to: NSEvent.mouseLocation) }
  override func mouseUp(with event: NSEvent) { end(at: NSEvent.mouseLocation) }
  func begin(at point: NSPoint) {
    start = point
    dragged = false
    initial = window?.frame.origin ?? .zero
  }
  func move(to v: NSPoint) {
    guard dragged || hypot(v.x - start.x, v.y - start.y) >= 4 else { return }
    dragged = true
    window?.setFrameOrigin(NSPoint(x: initial.x + v.x - start.x, y: initial.y + v.y - start.y))
  }
  func end(at point: NSPoint) {
    move(to: point)
    if dragged { onDragEnd?() } else { onClick?() }
  }
  override func updateTrackingAreas() {
    super.updateTrackingAreas()
    if let tracking = tracking { removeTrackingArea(tracking) }
    tracking = NSTrackingArea(
      rect: bounds, options: [.activeAlways, .mouseEnteredAndExited, .inVisibleRect], owner: self,
      userInfo: nil)
    addTrackingArea(tracking!)
  }
  override func mouseEntered(with event: NSEvent) {
    hover = true
    onHover?(true)
  }
  override func mouseExited(with event: NSEvent) {
    hover = false
    onHover?(false)
  }
}

final class Pet: NSObject, NSApplicationDelegate {
  var panel: NSPanel!
  let body = TouchView(frame: NSRect(x: 0, y: 0, width: 182, height: 178))
  let img = NSImageView(frame: NSRect(x: 0, y: 0, width: 182, height: 132))
  let bubble = NSTextField(labelWithString: "我在呢")
  let dot = NSView(frame: NSRect(x: 139, y: 102, width: 11, height: 11))
  var timer: Timer?
  var signal = Signal(avatar: "ink", state: "idle", unread: false)
  var misses = 0
  var busy = false
  var key = ""
  var session: URLSession!
  var item: NSStatusItem!
  var opening = false
  var launchProblem = false
  func applicationDidFinishLaunching(_ notification: Notification) {
    let cfg = URLSessionConfiguration.ephemeral
    cfg.timeoutIntervalForRequest = 3
    cfg.httpCookieStorage = nil
    session = URLSession(configuration: cfg)
    panel = NSPanel(
      contentRect: body.bounds, styleMask: [.nonactivatingPanel, .borderless], backing: .buffered,
      defer: false)
    panel.level = .floating
    panel.backgroundColor = .clear
    panel.isOpaque = false
    panel.hidesOnDeactivate = false
    panel.hasShadow = false
    panel.isReleasedWhenClosed = false
    panel.collectionBehavior = [
      .canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle,
    ]
    panel.contentView = body
    img.imageScaling = .scaleProportionallyUpOrDown
    img.setAccessibilityLabel("Pilo 桌面伙伴")
    img.wantsLayer = true
    img.layer?.shadowColor = NSColor.black.cgColor
    img.layer?.shadowOpacity = 0.09
    img.layer?.shadowRadius = 5
    img.layer?.shadowOffset = CGSize(width: 0, height: -3)
    body.addSubview(img)
    bubble.frame = NSRect(x: 24, y: 137, width: 134, height: 30)
    bubble.font = NSFont.systemFont(ofSize: 13, weight: .medium)
    bubble.textColor = NSColor(calibratedRed: 0.20, green: 0.19, blue: 0.34, alpha: 1)
    bubble.alignment = .center
    bubble.wantsLayer = true
    bubble.layer?.backgroundColor = NSColor.white.withAlphaComponent(0.96).cgColor
    bubble.layer?.cornerRadius = 14
    bubble.layer?.borderColor =
      NSColor(calibratedRed: 0.81, green: 0.8, blue: 0.96, alpha: 0.78).cgColor
    bubble.layer?.borderWidth = 1
    bubble.alphaValue = 0
    body.addSubview(bubble)
    dot.wantsLayer = true
    dot.layer?.cornerRadius = 5.5
    dot.layer?.backgroundColor = NSColor.systemOrange.cgColor
    dot.layer?.borderWidth = 2
    dot.layer?.borderColor = NSColor.white.cgColor
    dot.isHidden = true
    body.addSubview(dot)
    body.onHover = { [weak self] _ in self?.refresh() }
    body.onClick = { [weak self] in self?.chat() }
    body.onDragEnd = { [weak self] in self?.savePosition() }
    body.toolTip = "点一下回到 Pilo 工作台 · 拖动换位置 · 右键打开菜单"
    body.menu = menu()
    item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    item.button?.image = NSImage(systemSymbolName: "sparkles", accessibilityDescription: "Pilo")
    item.menu = menu()
    position()
    refresh()
    if options.contains("--self-test-click") {
      body.begin(at: .zero)
      body.end(at: NSPoint(x: 1, y: 1))
      return
    }
    if options.contains("--self-test") {
      let probe = TouchView()
      var clicks = 0
      var drags = 0
      probe.onClick = { clicks += 1 }
      probe.onDragEnd = { drags += 1 }
      probe.begin(at: .zero)
      probe.end(at: NSPoint(x: 2, y: 1))
      probe.begin(at: .zero)
      probe.move(to: NSPoint(x: 30, y: 12))
      probe.end(at: .zero)
      let ok =
        panel.level == .floating && body.menu?.items.first?.action == #selector(chat)
        && clicks == 1 && drags == 1 && workbench() != nil
        && looks.allSatisfy { name in
          signal = Signal(avatar: name, state: "idle", unread: false)
          refresh()
          return img.image?.isValid == true
        }
      print(ok ? "OK: desktop companion loaded" : "FAILED: desktop artwork unavailable")
      DispatchQueue.main.async { NSApp.terminate(nil) }
      return
    }
    panel.orderFrontRegardless()
    fetch()
    timer = Timer.scheduledTimer(withTimeInterval: 2.2, repeats: true) { [weak self] _ in
      self?.fetch()
    }
  }
  func menu() -> NSMenu {
    let m = NSMenu()
    for (name, cmd) in [
      ("打开 Pilo 工作台", #selector(chat)), ("显示或隐藏", #selector(toggle)), ("回到右下角", #selector(reset)),
      ("退出桌面伙伴", #selector(quit)),
    ] {
      let action = NSMenuItem(title: name, action: cmd, keyEquivalent: "")
      action.target = self
      m.addItem(action)
    }
    return m
  }
  @objc func toggle() {
    if panel.isVisible { panel.orderOut(nil) } else { panel.orderFrontRegardless() }
  }
  @objc func chat() {
    guard !opening else { return }
    let probe = options.contains("--self-test-click")
    guard let host = workbench(), let identifier = host.bundleIdentifier else {
      if probe { exit(3) }
      showLaunchProblem()
      return
    }
    let url = host.bundleURL.resolvingSymlinksInPath()
    let running = NSRunningApplication.runningApplications(withBundleIdentifier: identifier).filter
    {
      !$0.isTerminated && $0.bundleURL?.resolvingSymlinksInPath().path == url.path
    }
    if !running.isEmpty {
      // An ordered-out window needs an explicit reveal, not just process activation.
      // Only the matching app instance and service port will receive this event.
      for app in running {
        DistributedNotificationCenter.default().postNotificationName(
          Notification.Name("local.pilo.revealWorkbench"),
          object: "\(app.processIdentifier):\(port)", userInfo: nil, deliverImmediately: true)
      }
      if probe {
        print("OK: companion requested workbench")
        NSApp.terminate(nil)
      }
      return
    }
    if probe { exit(4) }
    opening = true
    let config = NSWorkspace.OpenConfiguration()
    config.activates = true
    config.createsNewApplicationInstance = false
    config.environment = ["PILO_PORT": String(port)]
    NSWorkspace.shared.openApplication(at: url, configuration: config) { [weak self] app, error in
      DispatchQueue.main.async {
        self?.opening = false
        if app == nil || error != nil { self?.showLaunchProblem() }
      }
    }
  }
  func showLaunchProblem() {
    launchProblem = true
    refresh()
    DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in
      self?.launchProblem = false
      self?.refresh()
    }
  }
  @objc func reset() {
    UserDefaults.standard.removeObject(forKey: "PiloOrigin")
    position()
  }
  @objc func quit() { NSApp.terminate(nil) }
  func savePosition() {
    UserDefaults.standard.set(NSStringFromPoint(panel.frame.origin), forKey: "PiloOrigin")
  }
  func position() {
    if let value = UserDefaults.standard.string(forKey: "PiloOrigin") {
      let point = NSPointFromString(value)
      if NSScreen.screens.contains(where: {
        $0.visibleFrame.contains(NSPoint(x: point.x + 91, y: point.y + 70))
      }) {
        panel.setFrameOrigin(point)
        return
      }
    }
    let area = NSScreen.main?.visibleFrame ?? .zero
    panel.setFrameOrigin(NSPoint(x: area.maxX - body.bounds.width - 14, y: area.minY + 22))
  }
  func refresh() {
    let chosen = looks.contains(signal.avatar) ? signal.avatar : "ink"
    let pose =
      wideLooks.contains(chosen) || chosen == "classic"
      ? chosen : (poses[signal.state] ?? chosen)
    if pose != key {
      let file = pose == "classic" ? "cloud.svg" : "pilo-" + pose + ".webp"
      img.image = NSImage(contentsOf: artPath.appendingPathComponent(file))
      img.frame =
        wideLooks.contains(pose)
        ? NSRect(x: -34, y: 0, width: 250, height: 130)
        : NSRect(x: 20, y: 0, width: 142, height: 136)
      key = pose
    }
    let quiet = signal.state == "working" && !body.hover
    let reduce = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    if let layer = img.layer {
      if reduce || quiet || body.hover || signal.state != "idle" {
        layer.removeAnimation(forKey: "resting")
      } else if layer.animation(forKey: "resting") == nil {
        let float = CABasicAnimation(keyPath: "transform.translation.y")
        float.fromValue = 0
        float.toValue = 3
        float.duration = 3.5
        float.autoreverses = true
        float.repeatCount = .infinity
        float.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        layer.add(float, forKey: "resting")
      }
    }
    img.alphaValue = quiet ? 0.54 : 1
    dot.isHidden = !signal.unread
    let status = signal.unread && signal.state == "idle" ? "waiting" : signal.state
    let text =
      launchProblem
      ? "工作台未能打开"
      : (body.hover && status == "idle" ? "回到工作台" : (states[status] ?? "我在呢"))
    bubble.stringValue = "\n" + text
    let attr = NSMutableParagraphStyle()
    attr.alignment = .center
    attr.minimumLineHeight = 19
    bubble.attributedStringValue = NSAttributedString(
      string: text,
      attributes: [
        .font: NSFont.systemFont(ofSize: 13, weight: .medium), .foregroundColor: bubble.textColor!,
        .paragraphStyle: attr, .baselineOffset: -6,
      ])
    let w = max(82, CGFloat(text.count) * 14 + 29)
    bubble.frame = NSRect(x: (182 - w) / 2, y: 138, width: w, height: 30)
    NSAnimationContext.runAnimationGroup { ctx in
      ctx.duration = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion ? 0 : 0.18
      bubble.animator().alphaValue =
        (launchProblem || body.hover || (status != "idle" && !quiet)) ? 1 : 0
    }
  }
  func fetch() {
    if busy { return }
    busy = true
    let url = server.appendingPathComponent("api/desktop/state")
    session.dataTask(with: url) { [weak self] data, _, _ in
      let value = data.flatMap { try? JSONDecoder().decode(Signal.self, from: $0) }
      DispatchQueue.main.async {
        guard let self = self else { return }
        self.busy = false
        if let state = value {
          self.signal = state
          self.misses = 0
          self.refresh()
        } else {
          self.misses += 1
          if self.misses >= 5 { self.quit() }
        }
      }
    }.resume()
  }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let pet = Pet()
app.delegate = pet
app.run()
