import SwiftUI
import WebKit

/// Commands run only on the current page in this app's temporary WebKit view.
/// Nothing from a page is interpreted as a user request.
@MainActor final class WebControls: NSObject, ObservableObject, WKNavigationDelegate {
  let page: WKWebView
  let initial: URL
  @Published var status = "Opening…"
  @Published var title = ""
  @Published var busy = true
  @Published var input = ""
  private(set) var epoch = UUID()
  private var current: Task<Void, Never>?
  private var started = false
  private var pendingHost: String?
  private var allowedToOperate = true
  var visible: Bool {
    page.window?.windowScene?.activationState == .foregroundActive && allowedToOperate
  }
  init(url: URL) {
    initial = url
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    config.preferences.javaScriptCanOpenWindowsAutomatically = false
    page = WKWebView(frame: .zero, configuration: config)
    super.init()
    page.navigationDelegate = self
    page.allowsBackForwardNavigationGestures = true
  }
  func start() {
    allowedToOperate = true
    guard !started, PageCommand.allows(initial, from: initial) else { return }
    started = true
    page.load(URLRequest(url: initial))
  }
  func stop(_ text: String = "Stopped.") {
    epoch = UUID()
    current?.cancel()
    current = nil
    pendingHost = nil
    page.stopLoading()
    busy = false
    status = text
  }
  func suspend() {
    allowedToOperate = false
    stop("Paused. Check the page before continuing.")
  }
  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let target = action.request.url, action.targetFrame?.isMainFrame == true,
      PageCommand.allows(target, from: initial), action.request.httpMethod == "GET",
      !action.shouldPerformDownload
    else {
      if action.targetFrame?.isMainFrame != false {
        stop("This navigation needs a different site or an unsupported action.")
      }
      decisionHandler(.cancel)
      return
    }
    decisionHandler(.allow)
  }
  func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
    epoch = UUID()
    current?.cancel()
    busy = true
    status = "Opening…"
  }
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    guard let url = page.url, PageCommand.allows(url, from: initial) else {
      stop("Couldn’t verify the page.")
      return
    }
    epoch = UUID()
    title = page.title ?? url.host ?? ""
    let expected = pendingHost
    pendingHost = nil
    busy = false
    status =
      expected != nil && expected != url.host
      ? "The site redirected. Check the destination." : "Loaded \(title.prefix(96))"
  }
  func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
    failed(error)
  }
  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) { failed(error) }
  private func failed(_ e: Error) {
    if (e as NSError).code != NSURLErrorCancelled {
      stop("Couldn’t load this page. Check the connection.")
    }
  }
  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
    stop("Page closed. Open it again.")
  }
  func perform(_ text: String) {
    input = ""
    guard let cmd = PageCommand.parse(text) else {
      status = "Try “Show links”, “Tap English”, “Scroll down” or “Go back”."
      return
    }
    if cmd == .stop {
      stop()
      return
    }
    guard visible, !busy, !page.isLoading, let original = page.url,
      PageCommand.allows(original, from: initial)
    else { return }
    switch cmd {
    case .stop: return
    case .title:
      status = page.title ?? original.host ?? "Untitled"
      return
    case .back, .forward:
      let backward = cmd == .back
      guard backward ? page.canGoBack : page.canGoForward else {
        status = "No page in that direction."
        return
      }
      busy = true
      if backward { page.goBack() } else { page.goForward() }
      return
    case .scroll(let direction):
      let scroll = page.scrollView
      let from = scroll.contentOffset.y
      let top = -scroll.adjustedContentInset.top
      let bottom = max(
        top, scroll.contentSize.height - scroll.bounds.height + scroll.adjustedContentInset.bottom)
      let next = min(bottom, max(top, from + CGFloat(direction) * scroll.bounds.height * 0.74))
      scroll.setContentOffset(CGPoint(x: scroll.contentOffset.x, y: next), animated: false)
      status = abs(scroll.contentOffset.y - from) > 1 ? "Scrolled." : "At the edge of the page."
      return
    default: break
    }
    let id = UUID()
    epoch = id
    busy = true
    current = Task { @MainActor [weak self] in
      guard let self else { return }
      do {
        let key: String
        if case .tap(let s) = cmd { key = s } else { key = "" }
        let result = try await scan(key: key, confirm: false)
        guard epoch == id, !Task.isCancelled, visible, page.url == original else { return }
        guard let action = result["action"] else {
          busy = false
          status = result["text"] ?? "No visible match."
          return
        }
        if action == "link" {
          guard let href = result["href"], let url = URL(string: href),
            PageCommand.allows(url, from: initial)
          else {
            busy = false
            status = "This link leaves the current site."
            return
          }
        }
        let final = try await scan(key: key, confirm: true)
        guard epoch == id, !Task.isCancelled, visible else { return }
        guard final["sent"] == "yes" else {
          busy = false
          status = final["text"] ?? "Target changed. Please try again."
          return
        }
        pendingHost = result["href"].flatMap { URL(string: $0)?.host }
        try await Task.sleep(for: .milliseconds(490))
        guard epoch == id, visible, !page.isLoading else { return }
        if action == "toggle" {
          let check =
            try await page.callAsyncJavaScript(
              Self.verify, arguments: [:], in: nil, contentWorld: .defaultClient) as? Bool
          guard epoch == id, visible else { return }
          status = check == true ? "Verified the menu changed." : "Tap sent. Change unverified."
        } else {
          status = page.url != original ? "Page changed." : "Tap sent. Navigation unverified."
        }
        pendingHost = nil
        busy = false
      } catch { if epoch == id { stop("The page changed. Try again.") } }
    }
  }
  private func scan(key: String, confirm: Bool) async throws -> [String: String] {
    try await page.callAsyncJavaScript(
      Self.find, arguments: ["key": key, "confirmTap": confirm], in: nil,
      contentWorld: .defaultClient) as? [String: String] ?? [:]
  }
  private static let verify = """
    const p=globalThis.mootTarget;
    return !!p && p.el.isConnected && p.el.getAttribute('aria-expanded')===(p.expanded==='true'?'false':'true')
    """
  private static let find = #"""
    const norm=s=>s.trim().toLowerCase().replace(/\s+/g,' ').replace(/[.!?]+$/,'');
    const visible=[];
    if(document.visibilityState!=='visible')return {text:'The page is no longer visible.'};
    for(const el of document.querySelectorAll('a[href],button[aria-expanded]')) {
      if(el.closest('[hidden],[inert],[aria-hidden="true"],[aria-disabled="true"],[disabled],[contenteditable],form')||el.hasAttribute('download')) continue;
      const b=el.getBoundingClientRect(),x=b.left+b.width/2,y=b.top+b.height/2;
      if(!b.width||!b.height||x<0||y<0||x>=innerWidth||y>=innerHeight||!el.contains(document.elementFromPoint(x,y)))continue;
      if(el.checkVisibility && !el.checkVisibility({opacityProperty:true,visibilityProperty:true}))continue;
      const label=(el.innerText||el.getAttribute('aria-label')||el.title||'').replace(/\s+/g,' ').trim();
      if(!label||label.length>100)continue;
      const href=el.tagName==='A'?el.href:'';
      if(href && (!href.startsWith('https://') || (el.target && el.target!=='_self')))continue;
      if(!href && (el.tagName!=='BUTTON'||!['true','false'].includes(el.getAttribute('aria-expanded'))))continue;
      if(/\b(buy|pay|subscribe|post|delete|remove|confirm|send|share|download|checkout|purchase|submit|book|order|authorize|connect|allow|accept|agree|install|transfer|sign in|sign out|log in|log out|unsubscribe)\b/i.test(label+' '+href))continue;
      visible.push({el,label,x,y,href,expanded:el.getAttribute('aria-expanded')});
    }
    if(!key)return {text:visible.slice(0,6).map(v=>v.label.slice(0,34)).join(' · ')||'No visible links or menus.'};
    const matches=visible.filter(v=>norm(v.label)===norm(key)||norm(v.label.split('·')[0])===norm(key)||norm(v.el.querySelector('strong')?.innerText||'')===norm(key));
    if(matches.length!==1)return {text:matches.length?'Multiple matches. Scroll to isolate one.':'No unique visible match. Try “Show links”.'};
    const m=matches[0],old=globalThis.mootTarget;
    if(!confirmTap){globalThis.mootTarget=m;return {action:m.href?'link':'toggle',href:m.href};}
    if(!old||m.el!==old.el||m.href!==old.href||m.label!==old.label||m.expanded!==old.expanded||Math.hypot(m.x-old.x,m.y-old.y)>2)return {text:'Target moved. Try again.'};
    m.el.click();
    return {sent:'yes'};
    """#
}

private struct PageSurface: UIViewRepresentable {
  let view: WKWebView
  func makeUIView(context: Context) -> WKWebView { view }
  func updateUIView(_ uiView: WKWebView, context: Context) {}
}

struct VoiceBrowser: View {
  @StateObject private var controls: WebControls
  @StateObject private var voice = Voice()
  @Environment(\.scenePhase) private var phase
  @Environment(\.dismiss) private var dismiss
  @FocusState private var editing: Bool
  init(url: URL) { _controls = StateObject(wrappedValue: WebControls(url: url)) }
  var body: some View {
    NavigationStack {
      VStack(spacing: 0) {
        PageSurface(view: controls.page)
        Divider()
        VStack(spacing: 8) {
          HStack {
            if controls.busy { ProgressView() }
            Text(
              voice.listening
                ? (voice.interim.isEmpty ? "Listening…" : voice.interim)
                : (!voice.status.isEmpty ? voice.status : controls.status)
            )
            .font(.subheadline).lineLimit(3).frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityIdentifier("pageStatus")
          }
          HStack {
            Button {
              editing = false
              voice.toggle()
            } label: {
              Image(systemName: voice.listening ? "waveform" : "mic.fill").frame(
                width: 44, height: 44)
            }.accessibilityLabel(voice.listening ? "Finish speaking" : "Speak a page command")
              .accessibilityInputLabels(["Microphone", "Speak", "Listen"])
              .disabled(controls.busy)
            TextField("Tap a link or scroll down", text: $controls.input)
              .textFieldStyle(.roundedBorder).focused($editing).autocorrectionDisabled()
              .submitLabel(.go).onSubmit { send(controls.input) }
            Button {
              send(controls.input)
            } label: {
              Image(systemName: "arrow.up.circle.fill").font(.title).frame(width: 44, height: 44)
            }.disabled(controls.input.isEmpty || controls.busy).accessibilityLabel(
              "Run page command")
          }
          HStack {
            Button("Links") { send("show links") }.frame(minHeight: 44)
            Spacer()
            Button {
              send("scroll up")
            } label: {
              Image(systemName: "arrow.up").frame(width: 44, height: 44)
            }.accessibilityLabel("Scroll up")
            Button {
              send("scroll down")
            } label: {
              Image(systemName: "arrow.down").frame(width: 44, height: 44)
            }.accessibilityLabel("Scroll down")
            Spacer()
            Button("Stop", role: .cancel) {
              editing = false
              voice.stop()
              controls.stop()
            }.frame(minWidth: 44, minHeight: 44)
          }
        }.padding(.horizontal).padding(.top, 8).background(.regularMaterial)
      }
      .navigationTitle(controls.page.url?.host ?? controls.initial.host ?? "Web")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .topBarLeading) {
          Button {
            send("go back")
          } label: {
            Image(systemName: "chevron.left")
          }.accessibilityLabel("Back")
        }
        ToolbarItem(placement: .topBarTrailing) { Button("Done") { dismiss() } }
      }
    }
    .onAppear {
      controls.start()
      voice.onText = { [weak controls] text in controls?.perform(text) }
    }
    .onChange(of: phase) { _, value in
      if value != .active {
        voice.stop()
        controls.suspend()
      } else {
        controls.start()
      }
    }
    .onDisappear {
      voice.stop()
      voice.onText = nil
      controls.suspend()
    }
  }
  private func send(_ text: String) {
    voice.stop()
    if editing {
      editing = false
      let saved = controls.epoch
      Task { @MainActor [weak controls] in
        try? await Task.sleep(for: .milliseconds(380))
        guard let controls, controls.visible, controls.epoch == saved else { return }
        controls.perform(text)
      }
    } else {
      controls.perform(text)
    }
  }
}
