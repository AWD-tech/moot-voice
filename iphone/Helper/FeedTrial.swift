import XCTest
import Vision

enum FeedTrial {
  static func instagram(_ app: XCUIApplication, authorized: () -> Bool) -> String {
    func view() -> Set<String>? {
      guard authorized(), app.state == .runningForeground, let root = try? app.snapshot(),
        !root.frame.isEmpty, !XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists
      else { return nil }
      var labels = [String](), stack = [root]
      while let item = stack.popLast() {
        stack.append(contentsOf: item.children)
        guard item.frame.intersects(root.frame) else { continue }
        if [.alert,.keyboard,.sheet,.secureTextField,.menu,.popover].contains(item.elementType) { return nil }
        if item.elementType == .staticText { labels.append(item.label) }
      }
      return FeedEvidence.identity(labels)
    }
    Thread.sleep(forTimeInterval: 0.6)
    guard let first = view(), authorized(), app.state == .runningForeground else { return "feedInterrupted" }
    app.swipeUp()
    Thread.sleep(forTimeInterval: 0.65)
    guard let second = view(), let last = view(), authorized(), app.state == .runningForeground,
      FeedEvidence.changed(before: first, after: second, settled: last) else { return "feedUnverified" }
    return "scrolled1"
  }

  private struct Frame {
    let screen: CGRect
    let nodes: [XCUIElementSnapshot]
    let shorts: Bool
    let timeline: Bool
    let content: Set<String>
  }

  static func run(_ app: XCUIApplication, shorts: Bool, count: Int, topic: VideoTopic? = nil, inspect: ((String, String) -> Void)? = nil, authorized: () -> Bool) -> String {
    guard (1...3).contains(count), !shorts || topic == nil else { return "blocked" }
    func active() -> Bool { authorized() && app.state == .runningForeground }
    func visibleLabels() -> [String] {
      guard active(), let pixels = XCUIScreen.main.screenshot().image.cgImage else { return [] }
      let request = VNRecognizeTextRequest()
      // The test runner is backgrounded while the feed is visible.
      // Use CPU to avoid Metal errors in a background process.
      request.usesCPUOnly = true
      request.recognitionLevel = .fast
      request.recognitionLanguages = ["en-US"]
      request.usesLanguageCorrection = false
      request.minimumTextHeight = 0.007
      do { try VNImageRequestHandler(cgImage: pixels).perform([request]) }
      catch {
        print("Feed OCR failed: " + String((error as NSError).code))
        return []
      }
      guard active() else { return [] }
      if request.results?.isEmpty != false {
        print("Feed OCR empty on " + String(pixels.width) + "x" + String(pixels.height))
      }
      return (request.results ?? []).compactMap { item in
        guard let value = item.topCandidates(1).first, value.confidence >= 0.30 else { return nil }
        return value.string.lowercased()
      }
    }
    func snapshot() -> Frame? {
      guard active(), let root = try? app.snapshot(), active() else { return nil }
      let screen = root.frame
      guard screen.width > 0, screen.height > screen.width else { print("Feed requires portrait"); return nil }
      var stack = [root], nodes = [XCUIElementSnapshot]()
      var window = false
      while let node = stack.popLast() {
        stack.append(contentsOf: node.children)
        guard node.frame.intersects(screen), !node.frame.isEmpty else { continue }
        switch node.elementType {
        case .alert, .sheet, .keyboard, .secureTextField, .popover, .menu:
          print("Feed obscured by element type " + String(node.elementType.rawValue))
          return nil
        case .window: window = true
        default: break
        }
        if screen.contains(CGPoint(x: node.frame.midX, y: node.frame.midY)),
           !node.frame.isEmpty { nodes.append(node) }
      }
      guard window, active() else { print("Feed window unavailable"); return nil }
      if nodes.count <= 5 {
        // UIKit can initially expose just the application shell. Query
        // native controls again before falling back to visible text.
        let extra = app.descendants(matching: .any).allElementsBoundByIndex.prefix(16)
        for element in extra {
          if let node = try? element.snapshot(), !node.frame.isEmpty, node.frame.intersects(screen) {
            if [.secureTextField,.keyboard,.alert,.sheet,.popover,.menu].contains(node.elementType) { return nil }
            nodes.append(node)
          }
        }
      }
      let labels = nodes.map { ($0.label.isEmpty ? ($0.value as? String ?? "") : $0.label).lowercased() }
      let ids = nodes.map { $0.identifier.lowercased() }
      func has(_ key: String) -> Bool {
        labels.contains { $0 == key || $0.hasPrefix(key + ",") || $0.hasPrefix(key + " ") }
      }
      let rail = nodes.filter { $0.frame.midX > screen.minX + screen.width * 0.79 }
      let rightLabels = rail.map { ($0.identifier + " " + $0.label).lowercased() }
      func right(_ key: String) -> Bool { rightLabels.contains { $0.contains(key) } }
      let shortControls = (right("dislike") || right("don't like") || right("dis like")) &&
          (right("comment") || right("share") || right("remix"))
      let homeTabs = has("for you") && has("following")
      let homeID = ids.contains { $0.contains("hometimeline") || $0.contains("hometab") || $0.contains("homestream") }
      let timeline = homeTabs || (homeID && (has("for you") || has("following") || has("home")))
      let selectedShorts = nodes.contains {
        $0.frame.midY > screen.minY + 0.85 * screen.height && $0.isSelected &&
        $0.label.lowercased().hasPrefix("shorts")
      }
      let needVision = shorts ? !shortControls : !timeline
      let local = needVision ? visibleLabels() : []
      let homeFeed = timeline || FeedEvidence.timeline(labels) || FeedEvidence.timeline(local)
      let shortFeed = shortControls || (selectedShorts && (right("share") || right("comment") || right("remix")))
      var content = FeedEvidence.identity(nodes.compactMap { node in
        let y = (node.frame.midY - screen.minY) / screen.height
        let x = (node.frame.midX - screen.minX) / screen.width
        guard y > 0.12, y < 0.94, x < 0.82, node.frame.height < screen.height * 0.96,
              node.elementType != .slider, node.elementType != .progressIndicator else { return nil }
        return node.label.isEmpty ? (node.value as? String) : node.label
      })
      if content.isEmpty || !shorts && !timeline {
        content.formUnion(FeedEvidence.identity(needVision ? local : visibleLabels()))
      }
      print("Feed evidence: nodes=\(nodes.count) ocr=\(local.count) home=\(homeFeed) shorts=\(shortFeed) labels=\(content.count) selected=\(selectedShorts) rail=\(rail.count)")
      return Frame(screen: screen, nodes: nodes, shorts: shortFeed, timeline: homeFeed, content: content)
    }
    func matches(_ state: Frame) -> Bool { shorts ? state.shorts : state.timeline }
    func pause(_ tenths: Int) -> Bool {
      for _ in 0..<tenths {
        guard active() else { return false }
        Thread.sleep(forTimeInterval: 0.1)
      }
      return active()
    }
    guard pause(10) else { return "feedInterrupted" }
    var start = snapshot()
    if start == nil, pause(6) { start = snapshot() }
    guard let initial = start else { return "feedUnavailable" }
    // The mirrored session can expose just the app window. "Scroll X"
    // authorizes a native scroll of X itself. No blind taps, no repeat
    // when the resulting content cannot be verified.
    if !shorts, !initial.timeline, initial.content.isEmpty, initial.nodes.count <= 8,
       pause(3), let fresh = snapshot(), fresh.screen == initial.screen, fresh.content.isEmpty,
       fresh.nodes.count <= 8, active(), !XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists,
       active() {
      app.swipeUp()
      guard pause(7), let after = snapshot(), after.timeline, !after.content.isEmpty,
            let topic, active() else { return "feedUnverified" }
      return SpecificLike.video(app, topic: topic, inspect: inspect, authorized: authorized) ?? "feedUnverified"
    }
    if shorts && !initial.shorts {
      // The Shorts filter at the top of search results is not the navigation tab.
      func tab(_ view: Frame) -> XCUIElementSnapshot? {
        let buttons = view.nodes.filter {
          let name = $0.label.lowercased()
          return (name == "shorts" || name.hasPrefix("shorts,")) &&
            $0.frame.midY > view.screen.minY + 0.86 * view.screen.height &&
            $0.frame.width < 0.35 * view.screen.width &&
            $0.frame.height < 0.14 * view.screen.height && $0.isEnabled
        }
        return buttons.count == 1 ? buttons.first : nil
      }
      guard let candidate = tab(initial), let current = snapshot(), !current.shorts,
            let checked = tab(current), candidate.frame == checked.frame,
            current.screen == initial.screen, active() else { return "noShortsTab" }
      let p = CGVector(dx: (checked.frame.midX - current.screen.minX) / current.screen.width,
                       dy: (checked.frame.midY - current.screen.minY) / current.screen.height)
      app.coordinate(withNormalizedOffset: p).tap()
      guard pause(11) else { return "feedInterrupted" }
    }
    func loaded() -> Frame? {
      for _ in 0..<4 {
        guard active(), let candidate = snapshot(), candidate.screen == initial.screen else { return nil }
        if matches(candidate), !candidate.content.isEmpty { return candidate }
        guard pause(3) else { return nil }
      }
      return nil
    }
    var completed = 0
    for _ in 0..<count {
      guard let before = loaded(), before.screen == initial.screen,
            !before.content.isEmpty else { return completed == 0 ? "feedUnavailable" : "feedInterrupted" }
      guard pause(9), let fresh = snapshot(), matches(fresh), fresh.screen == before.screen,
            !fresh.content.isDisjoint(with: before.content), active() else { return "feedInterrupted" }
      if let topic, let outcome = SpecificLike.video(app, topic: topic, inspect: inspect, authorized: authorized) { return outcome }
      // A vertical drag through the content column avoids reaction buttons.
      let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.41, dy: 0.72))
      let to = app.coordinate(withNormalizedOffset: CGVector(dx: 0.41, dy: 0.21))
      guard active() else { return "feedInterrupted" }
      from.press(forDuration: 0.05, thenDragTo: to, withVelocity: .fast, thenHoldForDuration: 0)
      guard pause(5), let after = loaded(), after.screen == fresh.screen,
        pause(2), let settled = snapshot(), matches(settled), settled.screen == fresh.screen,
        FeedEvidence.changed(before: fresh.content, after: after.content, settled: settled.content),
        active() else { return "feedUnverified" }
      completed += 1
    }
    if let topic { return SpecificLike.video(app, topic: topic, inspect: inspect, authorized: authorized) ?? "noMatch" }
    return "scrolled" + String(completed)
  }
}

extension FeedTrial {
  static func videoLikes(limit:Int, authorized:()->Bool) {
    let app = XCUIApplication(bundleIdentifier:DeviceApp.x.bundle)
    guard (1...5).contains(limit), authorized() else { return }
    var count = 0
    func active()->Bool { authorized() && app.state == .runningForeground }
    var screen:XCUIScreen?
    func photo()->(CGImage,[UInt8])? {
      for s in screen.map({[$0]}) ?? XCUIScreen.screens {
        guard active(), let cg=s.screenshot().image.cgImage else {return nil}
        var a=[UInt8](repeating:0,count:390*844*4)
        a.withUnsafeMutableBytes { b in
          let c=CGContext(data:b.baseAddress,width:390,height:844,bitsPerComponent:8,bytesPerRow:1560,space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)
          c?.draw(cg,in:CGRect(x:0,y:0,width:390,height:844))
        }
        if a.strideSample {screen=s;return(cg,a)}
      }
      return nil
    }
    func pink(_ a:[UInt8],_ x:Int,_ y:Int)->Bool {
      let i=4*(390*y+x)
      return a[i]>175 && a[i+1]<102 && a[i+2]>55
    }
    func heart(_ a:[UInt8],_ y:Int)->Int? {
      func ink(_ x:Int,_ j:Int)->Bool {Int(a[(390*j+x)*4+1])>62}
      guard !ink(12,y), !ink(155,y), (362...378).filter({ink($0,y)}).count>=2,
        (62...81).filter({ink($0,y)}).count>=2 else{return nil}
      for x in 178...227 where !ink(x,y) && !pink(a,x,y) {
        func p(_ i:Int,_ j:Int)->Bool {ink(x+i,y+j) || ink(x+i,y+j+1)}
        if p(-7,-2) && p(7,-2) && p(-4,-6) && p(4,-6) && p(0,6) && !p(0,-2) && !p(0,2) && !p(-10,0) && !p(10,0){return x}
      }
      return nil
    }
    for _ in 0..<28 {
      guard count<limit,active(),let (cg,a)=photo() else{break}
      let o=VNRecognizeTextRequest()
      o.usesLanguageCorrection=false
      try? VNImageRequestHandler(cgImage:cg).perform([o])
      var found=false
      for line in o.results ?? [] {
        let b=line.boundingBox
        guard let t=line.topCandidates(1).first?.string,b.minX*390>55,b.minX*390<115,
          t.range(of:#"^[0-9]{1,2}:[0-9]{2}$"#,options:.regularExpression) != nil else{continue}
        let top=Int((1-b.midY)*844)
        guard top>130,top<710 else{continue}
        print("X video",top)
        for y in (top+22)...(top+58) {
          guard let x=heart(a,y),let (_,fresh)=photo(),heart(fresh,y)==x,active() else{continue}
          app.coordinate(withNormalizedOffset:CGVector(dx:CGFloat(x)/390,dy:CGFloat(y)/844)).tap()
          Thread.sleep(forTimeInterval:0.65)
          guard let (_,after)=photo(),pink(after,x,y) else{print("X uncertain");return}
          count+=1; print("X verified",count);found=true;break
        }
        if found{break}
      }
      if count==limit || !active(){break}
      app.swipeUp()
      Thread.sleep(forTimeInterval:0.48)
    }
    print("X total",count)
  }
}
private extension Array where Element==UInt8 {
  var strideSample:Bool { stride(from:0,to:count,by:164).contains { self[$0]>110 } }
}
