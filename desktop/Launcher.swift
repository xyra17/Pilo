import AppKit
import Foundation
import UserNotifications
import WebKit

// A local, single-origin viewer. Keep the web process ephemeral and give it no shell bridge.
let testing = CommandLine.arguments.contains("--self-test")
let options = ProcessInfo.processInfo.environment
#if PILO_STANDALONE
  let bundled = true
#else
  let bundled = false
#endif
let port = Int(options["PILO_PORT"] ?? (bundled ? "18769" : "8765")) ?? 0
guard (1024...65535).contains(port) else { exit(2) }
let server = URL(string: "http://127.0.0.1:\(port)/")!
let root = Bundle.main.bundleURL.deletingLastPathComponent()
let noticeCenter = UNUserNotificationCenter.current()
func local(_ url: URL?) -> Bool {
  url?.host == "127.0.0.1" && url?.port == port && url?.scheme == "http" && url?.user == nil
    && url?.password == nil
}

final class Pilo: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate,
  WKUIDelegate,
  WKDownloadDelegate, WKScriptMessageHandlerWithReply, UNUserNotificationCenterDelegate
{
  var window: NSWindow!
  var view: WKWebView!
  var owner: Process?
  var ready = false
  var waiting = false
  var exiting = false
  var probeStep = 0
  var lastBadges: Set<String>?
  var notificationsAllowed = false
  var timer: Timer?
  let status = NSTextField(labelWithString: "Pilo 正在准备…")
  let retry = NSButton(title: "再试一次", target: nil, action: nil)
  let indicator = NSProgressIndicator()
  let background = NSView()
  let client: URLSession = {
    let c = URLSessionConfiguration.ephemeral
    c.timeoutIntervalForRequest = 2
    c.urlCache = nil
    c.httpShouldSetCookies = false
    c.connectionProxyDictionary = [:]
    return URLSession(configuration: c)
  }()
  func applicationDidFinishLaunching(_ notification: Notification) {
    buildMenus()
    let size = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1280, height: 850)
    let rect = NSRect(
      x: 0, y: 0, width: min(1320, size.width * 0.91), height: min(870, size.height * 0.9))
    window = NSWindow(
      contentRect: rect, styleMask: [.titled, .closable, .miniaturizable, .resizable],
      backing: .buffered, defer: false)
    window.title = "Pilo"
    window.minSize = NSSize(width: 410, height: 540)
    window.isReleasedWhenClosed = false
    window.tabbingMode = .disallowed
    window.delegate = self
    DistributedNotificationCenter.default().addObserver(
      self, selector: #selector(revealWorkbench(_:)),
      name: Notification.Name("local.pilo.revealWorkbench"),
      object: "\(ProcessInfo.processInfo.processIdentifier):\(port)",
      suspensionBehavior: .deliverImmediately)
    window.center()
    if !testing { window.setFrameAutosaveName("PiloWindow") }
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    config.mediaTypesRequiringUserActionForPlayback = []
    config.preferences.javaScriptCanOpenWindowsAutomatically = false
    config.userContentController.addScriptMessageHandler(
      self, contentWorld: .page, name: "piloNotifications")
    view = WKWebView(frame: rect, configuration: config)
    view.autoresizingMask = [.width, .height]
    view.navigationDelegate = self
    view.uiDelegate = self
    view.allowsBackForwardNavigationGestures = false
    window.contentView = view
    showLoading()
    if !testing {
      showWindow()
      noticeCenter.delegate = self
      readPermission { _ in }
    }
    checkService(canLaunch: true, deadline: Date().addingTimeInterval(testing ? 75 : 200))
    if testing {
      DispatchQueue.main.asyncAfter(deadline: .now() + 90) { self.endTest(false, "Timed out") }
    }
  }
  func showLoading() {
    view.addSubview(background)
    background.frame = view.bounds
    background.autoresizingMask = [.width, .height]
    background.wantsLayer = true
    background.layer?.backgroundColor =
      NSColor(srgbRed: 0.96, green: 0.96, blue: 1, alpha: 1).cgColor
    let image = NSImageView(image: NSApp.applicationIconImage)
    image.imageScaling = .scaleProportionallyUpOrDown
    image.translatesAutoresizingMaskIntoConstraints = false
    image.setContentHuggingPriority(.defaultLow, for: .horizontal)
    image.setContentHuggingPriority(.defaultLow, for: .vertical)
    status.font = .systemFont(ofSize: 16, weight: .medium)
    status.textColor = NSColor(srgbRed: 0.21, green: 0.21, blue: 0.34, alpha: 1)
    status.alignment = .center
    status.maximumNumberOfLines = 4
    status.lineBreakMode = .byWordWrapping
    status.preferredMaxLayoutWidth = 360
    indicator.style = .spinning
    indicator.controlSize = .small
    indicator.startAnimation(nil)
    retry.target = self
    retry.action = #selector(restart)
    retry.isHidden = true
    let stack = NSStackView(views: [image, status, indicator, retry])
    stack.orientation = .vertical
    stack.alignment = .centerX
    stack.spacing = 13
    stack.translatesAutoresizingMaskIntoConstraints = false
    background.addSubview(stack)
    NSLayoutConstraint.activate([
      image.heightAnchor.constraint(equalToConstant: 104),
      image.widthAnchor.constraint(equalToConstant: 104),
      stack.centerXAnchor.constraint(equalTo: background.centerXAnchor),
      stack.centerYAnchor.constraint(equalTo: background.centerYAnchor),
      stack.widthAnchor.constraint(lessThanOrEqualTo: background.widthAnchor, multiplier: 0.84),
    ])
  }
  func error(_ text: String) {
    if testing { endTest(false, text) }
    ready = false
    if background.superview == nil {
      view.addSubview(background)
      background.frame = view.bounds
    }
    indicator.stopAnimation(nil)
    indicator.isHidden = true
    retry.isHidden = false
    status.stringValue = text
  }
  @objc func restart() {
    status.stringValue = "正在连接你的 Pilo…"
    indicator.isHidden = false
    indicator.startAnimation(nil)
    retry.isHidden = true
    checkService(canLaunch: owner?.isRunning != true, deadline: Date().addingTimeInterval(200))
  }
  func checkService(canLaunch: Bool, deadline: Date) {
    guard !exiting, !ready, !waiting else { return }
    guard deadline > Date() else {
      error(bundled ? "连接超时。请退出 Pilo 后重新打开。" : "连接超时。请双击「启动 Pilo.command」查看启动信息。")
      return
    }
    waiting = true
    client.dataTask(with: server.appendingPathComponent("api/health")) { data, response, _ in
      let obj = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
      DispatchQueue.main.async {
        self.waiting = false
        guard !self.exiting, !self.ready else { return }
        if obj?["app"] as? String == "pilo.personal", obj?["version"] as? String == "2.3",
          obj?["ui"] as? Bool == true, local(response?.url)
        {
          self.view.load(URLRequest(url: server, cachePolicy: .reloadIgnoringLocalCacheData))
          return
        }
        if response != nil {
          self.error("本机端口已被另一项服务或旧版 Pilo 使用。请退出旧版后再试。")
          return
        }
        if canLaunch {
          guard self.startService() else { return }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
          self.checkService(canLaunch: false, deadline: deadline)
        }
      }
    }.resume()
  }
  func startService() -> Bool {
    let child = Process()
    if bundled {
      guard let runtime = Bundle.main.resourceURL?.appendingPathComponent("Runtime/PiloService"),
        FileManager.default.isExecutableFile(atPath: runtime.path)
      else {
        error("应用中的本机服务不完整，请从原始安装包重新解压 Pilo。")
        return false
      }
      child.executableURL = runtime
      child.currentDirectoryURL = runtime.deletingLastPathComponent()
      var env = options
      env["PILO_PORT"] = String(port)
      env["PATH"] =
        "/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
      child.environment = env
      if !testing,
        NSRunningApplication.runningApplications(withBundleIdentifier: "com.electron.ollama")
          .isEmpty,
        let ollama = NSWorkspace.shared.urlForApplication(
          withBundleIdentifier: "com.electron.ollama")
      {
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = false
        NSWorkspace.shared.openApplication(at: ollama, configuration: cfg)
      }
    } else {
      let script = root.appendingPathComponent("scripts/start-service.sh")
      guard FileManager.default.fileExists(atPath: script.path) else {
        error("请将 Pilo.app 放回原来的项目文件夹，与「启动 Pilo.command」放在一起。")
        return false
      }
      child.executableURL = URL(fileURLWithPath: "/bin/zsh")
      child.arguments = [script.path]
      child.currentDirectoryURL = root
    }
    child.standardInput = FileHandle.nullDevice
    if !testing {
      child.standardOutput = FileHandle.nullDevice
      child.standardError = FileHandle.nullDevice
    }
    child.terminationHandler = { [weak self] process in
      DispatchQueue.main.async {
        guard let self, !self.exiting, self.owner === process else { return }
        self.owner = nil
        if process.terminationStatus != 0 || self.ready {
          self.error(
            bundled ? "本机服务已停止。请重试，或退出 Pilo 后重新打开。" : "本机服务已停止。可重新连接，或双击「启动 Pilo.command」查看详情。")
        }
      }
    }
    do {
      try child.run()
      owner = child
      return true
    } catch {
      self.error("无法启动本机服务，请检查项目文件夹是否可以访问。")
      return false
    }
  }
  func endTest(_ passed: Bool, _ description: String) -> Never {
    exiting = true
    print((passed ? "OK: " : "FAILED: ") + description)
    stopChild()
    exit(passed ? 0 : 1)
  }
  func stopChild() {
    if let child = owner, child.isRunning {
      child.terminate()
      if testing { child.waitUntilExit() }
    }
  }
  func applicationWillTerminate(_ notification: Notification) {
    exiting = true
    DistributedNotificationCenter.default().removeObserver(self)
    timer?.invalidate()
    stopChild()
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
  func applicationDidHide(_ notification: Notification) {
    guard ready else { return }
    view.evaluateJavaScript("window.dispatchEvent(new Event('pilo-hide'))")
    view.setMicrophoneCaptureState(.none, completionHandler: nil)
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    showWindow()
    return true
  }
  func showWindow() {
    if NSApp.isHidden { NSApp.unhide(nil) }
    if window.isMiniaturized { window.deminiaturize(nil) }
    window.makeKeyAndOrderFront(nil)
    if !testing { NSApp.activate(ignoringOtherApps: true) }
  }
  @objc func revealWorkbench(_ notification: Notification) {
    guard !exiting else { return }
    showWindow()
    if testing && probeStep > 0 {
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.55) { self.checkReveal() }
    }
  }
  func windowShouldClose(_ sender: NSWindow) -> Bool {
    guard ready else {
      sender.orderOut(nil)
      return false
    }
    view.evaluateJavaScript("!!document.querySelector('.composer.temporary')") { result, _ in
      if result as? Bool == true {
        let alert = NSAlert()
        alert.messageText = "结束临时对话并关闭窗口？"
        alert.informativeText = "临时消息和附件不会保留。"
        alert.addButton(withTitle: "继续聊天")
        alert.addButton(withTitle: "结束并清空")
        if alert.runModal() != .alertSecondButtonReturn { return }
        self.view.reload()
      } else {
        self.view.evaluateJavaScript("window.dispatchEvent(new Event('pilo-hide'))")
      }
      self.view.setMicrophoneCaptureState(.none, completionHandler: nil)
      sender.orderOut(nil)
    }
    return false
  }
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    guard local(webView.url) else { return }
    ready = true
    background.removeFromSuperview()
    if testing {
      verify(attempts: 80)
      return
    }
    if timer == nil {
      pollNotices()
      timer = Timer.scheduledTimer(withTimeInterval: 16, repeats: true) { [weak self] _ in
        self?.pollNotices()
      }
    }
  }
  func verify(attempts: Int) {
    let js = """
      (() => {
        const art=document.querySelector('.hero-art img')
        const input=document.querySelector('#composer')
        return !!(input && art?.complete && art.naturalWidth>0 &&
            input.getBoundingClientRect().width > 180 && window.webkit?.messageHandlers?.piloNotifications)
      })()
      """
    view.evaluateJavaScript(js) { value, _ in
      if value as? Bool == true {
        if CommandLine.arguments.contains("--check-workbench") {
          self.verifyCompanionClick()
          return
        }
        self.endTest(
          true,
          self.owner == nil
            ? "attached WKWebView, art, composer" : "cold launch, WKWebView, art, composer")
      }
      if attempts <= 0 { self.endTest(false, "WKWebView did not render Pilo") }
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) { self.verify(attempts: attempts - 1) }
    }
  }
  // Use an isolated instance and an invisible AppKit window. Exercise the same click
  // path as the floating helper and make sure the live web view was never replaced.
  func verifyCompanionClick() {
    guard testing && probeStep == 0 else { return }
    probeStep = 1
    window.alphaValue = 0
    window.animationBehavior = .none
    window.orderOut(nil)
    let typeDraft = """
      (() => {
        const field = document.querySelector('#composer')
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, 'Pilo test draft')
        field.dispatchEvent(new Event('input', {bubbles: true}))
        return field.value
      })()
      """
    view.evaluateJavaScript(typeDraft) { result, error in
      guard error == nil, result as? String == "Pilo test draft" else {
        self.endTest(false, "Unable to set the test draft")
      }
      self.clickCompanion()
    }
  }
  func clickCompanion() {
    let helper =
      bundled
      ? Bundle.main.resourceURL!.appendingPathComponent("Runtime/_internal/build/PiloCompanion")
      : root.appendingPathComponent("build/PiloCompanion")
    let child = Process()
    child.executableURL = helper
    child.arguments = [server.absoluteString, "--self-test-click"]
    child.terminationHandler = { child in
      if child.terminationStatus != 0 {
        DispatchQueue.main.async { self.endTest(false, "Companion could not locate its own app") }
      }
    }
    do { try child.run() } catch { endTest(false, "Companion did not start") }
    let step = probeStep
    DispatchQueue.main.asyncAfter(deadline: .now() + 6) {
      if self.probeStep == step { self.endTest(false, "Companion reveal timed out") }
    }
  }
  func checkReveal() {
    guard window.isVisible && !window.isMiniaturized && !NSApp.isHidden else {
      endTest(false, "Workbench did not become visible")
    }
    view.evaluateJavaScript("document.querySelector('#composer').value") { result, _ in
      guard result as? String == "Pilo test draft" else { self.endTest(false, "Lost the draft") }
      if self.probeStep == 3 {
        self.endTest(true, "companion restored closed, minimized and hidden workbench, kept draft")
      }
      self.probeStep += 1
      if self.probeStep == 2 { self.window.miniaturize(nil) } else { NSApp.hide(nil) }
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.55) {
        guard self.probeStep == 2 ? self.window.isMiniaturized : NSApp.isHidden else {
          self.endTest(false, "Could not prepare the workbench visibility test")
        }
        self.clickCompanion()
      }
    }
  }
  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) {
    if (error as NSError).code != NSURLErrorCancelled { self.error("本机连接中断了，请稍后重试。") }
  }
  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let url = action.request.url else {
      decisionHandler(.cancel)
      return
    }
    if action.shouldPerformDownload
      && (local(url) || url.absoluteString.hasPrefix("blob:" + server.absoluteString))
    {
      decisionHandler(.download)
    } else if local(url) && action.targetFrame?.isMainFrame == true {
      decisionHandler(.allow)
    } else {
      if action.navigationType == .linkActivated, ["https", "http"].contains(url.scheme ?? ""),
        !testing, !local(url), url.user == nil, url.password == nil
      {
        NSWorkspace.shared.open(url)
      }
      decisionHandler(.cancel)
    }
  }
  func webView(
    _ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload
  ) {
    download.delegate = self
  }
  func download(
    _ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
    completionHandler: @escaping (URL?) -> Void
  ) {
    guard !testing else {
      completionHandler(nil)
      return
    }
    let panel = NSSavePanel()
    panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
    panel.canCreateDirectories = true
    panel.beginSheetModal(for: window) { result in
      completionHandler(result == .OK ? panel.url : nil)
    }
  }
  func download(_ download: WKDownload, didFailWithError downloadError: Error, resumeData: Data?) {
    guard (downloadError as NSError).code != NSURLErrorCancelled else { return }
    let alert = NSAlert()
    alert.messageText = "文件没有保存成功"
    alert.informativeText = "请换一个文件名或目录再试。"
    alert.beginSheetModal(for: window)
  }
  func webView(
    _ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
    initiatedByFrame frame: WKFrameInfo,
    completionHandler: @escaping ([URL]?) -> Void
  ) {
    guard frame.isMainFrame, local(webView.url), !testing else {
      completionHandler(nil)
      return
    }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false
    panel.canChooseFiles = true
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection
    panel.beginSheetModal(for: window) { result in
      completionHandler(result == .OK ? panel.urls : nil)
    }
  }
  func webView(
    _ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
    initiatedByFrame frame: WKFrameInfo,
    type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void
  ) {
    let allowed =
      !testing && frame.isMainFrame && type == .microphone && origin.host == "127.0.0.1"
      && origin.port == port && origin.protocol == "http"
    decisionHandler(allowed ? .prompt : .deny)
  }
  func webView(
    _ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
    initiatedByFrame frame: WKFrameInfo,
    completionHandler: @escaping (Bool) -> Void
  ) {
    guard local(webView.url), !testing else {
      completionHandler(false)
      return
    }
    let alert = NSAlert()
    alert.messageText = "请确认"
    alert.informativeText = message
    alert.addButton(withTitle: "取消")
    alert.addButton(withTitle: "继续")
    alert.beginSheetModal(for: window) { result in
      completionHandler(result == .alertSecondButtonReturn)
    }
  }
  func readPermission(_ completion: @escaping (String) -> Void) {
    noticeCenter.getNotificationSettings { settings in
      DispatchQueue.main.async {
        let state = settings.authorizationStatus
        self.notificationsAllowed = state == .authorized || state == .provisional
        completion(
          self.notificationsAllowed ? "granted" : state == .notDetermined ? "default" : "denied")
      }
    }
  }
  func userContentController(
    _ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
    replyHandler: @escaping (Any?, String?) -> Void
  ) {
    let origin = message.frameInfo.securityOrigin
    guard message.frameInfo.isMainFrame, message.name == "piloNotifications",
      origin.host == "127.0.0.1",
      origin.port == port, origin.protocol == "http", !testing, let action = message.body as? String
    else {
      replyHandler("unsupported", nil)
      return
    }
    if action == "request" {
      noticeCenter.requestAuthorization(options: [.alert, .sound]) { _, _ in
        self.readPermission { replyHandler($0, nil) }
      }
    } else {
      readPermission { replyHandler($0, nil) }
    }
  }
  func pollNotices() {
    guard ready && notificationsAllowed else { return }
    client.dataTask(with: server.appendingPathComponent("api/desktop/badges")) { data, _, _ in
      guard let data, let ids = try? JSONDecoder().decode([String].self, from: data) else { return }
      DispatchQueue.main.async {
        let current = Set(ids)
        defer { self.lastBadges = current }
        guard let previous = self.lastBadges else { return }
        noticeCenter.removeDeliveredNotifications(
          withIdentifiers: Array(previous.subtracting(current)))
        let new = current.subtracting(previous)
        guard let id = new.first, !self.window.isKeyWindow else { return }
        let content = UNMutableNotificationContent()
        content.title = "Pilo"
        content.body = new.count == 1 ? "有一条新提醒，点开看看吧。" : "有 \(new.count) 条新提醒。"
        content.sound = .default
        noticeCenter.add(UNNotificationRequest(identifier: id, content: content, trigger: nil))
      }
    }.resume()
  }
  func userNotificationCenter(
    _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
    withCompletionHandler completionHandler: @escaping () -> Void
  ) {
    DispatchQueue.main.async {
      self.showWindow()
      self.view.evaluateJavaScript("window.dispatchEvent(new Event('pilo-notices'))")
      completionHandler()
    }
  }
  func menu(_ name: String, _ items: [(String, Selector, String)]) {
    let entry = NSMenuItem()
    let menu = NSMenu(title: name)
    for (text, selector, key) in items {
      if text.isEmpty {
        menu.addItem(.separator())
        continue
      }
      let item = NSMenuItem(title: text, action: selector, keyEquivalent: key)
      if selector == #selector(keyAction(_:)) || selector == #selector(browser) {
        item.target = self
      }
      if selector == #selector(browser) || text == "重做" {
        item.keyEquivalentModifierMask = [.command, .shift]
      }
      menu.addItem(item)
    }
    entry.submenu = menu
    NSApp.mainMenu?.addItem(entry)
  }
  func buildMenus() {
    NSApp.mainMenu = NSMenu()
    let space = ("", #selector(keyAction(_:)), "")
    menu(
      "Pilo",
      [
        ("关于 Pilo", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), space,
        ("设置…", #selector(keyAction(_:)), ","), ("在浏览器中打开", #selector(browser), "b"), space,
        ("隐藏 Pilo", #selector(NSApplication.hide(_:)), "h"),
        ("退出 Pilo", #selector(NSApplication.terminate(_:)), "q"),
      ])
    menu(
      "对话",
      [
        ("新对话", #selector(keyAction(_:)), "k"), ("搜索对话", #selector(keyAction(_:)), "f"), space,
        ("关闭窗口", #selector(NSWindow.performClose(_:)), "w"),
      ])
    menu(
      "编辑",
      [
        ("撤销", NSSelectorFromString("undo:"), "z"), ("重做", NSSelectorFromString("redo:"), "z"),
        space,
        ("剪切", #selector(NSText.cut(_:)), "x"), ("复制", #selector(NSText.copy(_:)), "c"),
        ("粘贴", #selector(NSText.paste(_:)), "v"), ("全选", #selector(NSText.selectAll(_:)), "a"),
      ])
    menu(
      "窗口",
      [
        ("最小化", #selector(NSWindow.performMiniaturize(_:)), "m"),
        ("缩放", #selector(NSWindow.performZoom(_:)), ""),
      ])
  }
  @objc func keyAction(_ sender: NSMenuItem) {
    guard [",", "k", "f"].contains(sender.keyEquivalent), ready else { return }
    showWindow()
    view.evaluateJavaScript(
      "window.dispatchEvent(new KeyboardEvent('keydown',{key:'\(sender.keyEquivalent)',metaKey:true}))"
    )
  }
  @objc func browser() { if ready { NSWorkspace.shared.open(server) } }
}

let app = NSApplication.shared
let delegate = Pilo()
app.setActivationPolicy(testing ? .accessory : .regular)
app.delegate = delegate
app.run()
