import XCTest
import Vision

enum ProfileTrial {
  private struct Session {
    let task: ProfileTask
    let owner: String
    let proof: UUID
    let grid: [String]
    let known: [String]
    let progress: ProfileProgress
    let expires: ContinuousClock.Instant
    var feed: [[Int]] = []
  }
  private static var session: Session?
  private struct Entry {
    let label: String
    let frame: CGRect
  }
  static func run(_ task: ProfileTask, owner: String, proof: UUID?, visible: String? = nil,
                  currentFeed: ProfileProgress? = nil, authorized: () -> Bool) -> [String:JSONValue] {
    let checkpoint = ContinuousClock.now + .seconds(7)
    let previous = session
    session = nil
    let app = XCUIApplication(bundleIdentifier: DeviceApp.instagram.bundle)
    let moot = XCUIApplication(bundleIdentifier: "org.mootvoice.mobile")
    var liked = 0, checked = 0
    func result(_ status: String) -> [String:JSONValue] {
      print("Profile check: \(status) checked=\(checked) liked=\(liked)")
      return ["status":.string(status), "target":.string(DeviceApp.instagram.bundle),
        "checked":.string(String(checked)), "liked":.string(String(liked))]
    }
    func active() -> Bool { authorized() && app.state == .runningForeground }
    let inspect = proof == nil && (visible == "inspect" || visible == "header")
    guard authorized(), task.valid, currentFeed != nil ? active() : (inspect || moot.state == .runningForeground),
      #available(iOS 16.4, *), let link = task.link else { return result("blocked") }
    if let proof {
      guard let previous, previous.owner == owner, previous.proof == proof, previous.expires > .now,
            previous.task == task, task.count > 0 else { return result("expired") }
      checked = previous.progress.checked
      liked = previous.progress.liked
      app.activate()
    } else if !inspect && currentFeed == nil {
      app.open(link)
    }
    guard app.wait(for: .runningForeground, timeout: 3) else { return result("notOpen") }

    let blocked: [XCUIElement.ElementType] = [.alert,.menu,.popover,.secureTextField,.keyboard,.sheet,.webView]
    func postCells(_ label: String) -> XCUIElementQuery {
      app.cells.containing(NSPredicate(format: "label == %@", label))
    }
    func snapshot(post: String? = nil) -> (CGRect, [XCUIElementSnapshot])? {
      guard active(), let root = try? app.snapshot(), !root.frame.isEmpty,
        !XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists else { return nil }
      var stack = [root], nodes = [XCUIElementSnapshot]()
      while let node = stack.popLast() {
        stack += node.children
        guard node.frame.intersects(root.frame), !node.frame.isEmpty else { continue }
        if blocked.contains(node.elementType) { return nil }
        nodes.append(node)
      }
      // Mirroring can expose only the app shell in the root snapshot. Ask
      // XCTest for matching descendants directly, preserving native cell ownership.
      if !nodes.contains(where: { $0.elementType == .button || $0.elementType == .staticText }) {
        let descendants = app.descendants(matching: .any)
        let obstruction = NSPredicate(format: "elementType IN %@", blocked.map { NSNumber(value: $0.rawValue) })
        guard active(), !descendants.matching(obstruction).firstMatch.exists else { return nil }
        let query: XCUIElementQuery
        if let post {
          query = postCells(post)
        } else {
          query = descendants.matching(NSPredicate(format:
            "label BEGINSWITH[c] %@ OR label BEGINSWITH[c] %@ OR label ==[c] 'verified' OR " +
            "label BEGINSWITH[c] 'photo' OR label BEGINSWITH[c] 'video' OR " +
            "label BEGINSWITH[c] 'reel' OR label BEGINSWITH[c] 'carousel'", task.handle, "@"+task.handle))
        }
        let matches = query.allElementsBoundByIndex
        guard matches.count <= 48 else { return nil }
        nodes.removeAll()
        for element in matches {
          guard authorized(), let node = try? element.snapshot() else { return nil }
          if !node.frame.isEmpty, root.frame.intersects(node.frame) { nodes.append(node) }
        }
      }
      return active() ? (root.frame, nodes) : nil
    }
    var header: CGRect?
    var visual: ProfileImage?
    // Consume the local video source on demand. No network stream, recording
    // or Mac screen. Drop each frame after processing and stop on app change.
    var source: XCUIScreen?
    func capture(feed: Bool = false) -> ProfileImage? {
      guard active() else { return nil }
      let screens = XCUIScreen.screens
      if source == nil { print("Profile displays: \(screens.count)") }
      // Pin the first matching portrait display. Never switch while a tap is pending.
      for screen in source.map({ [$0] }) ?? screens {
        guard active(), let image = screen.screenshot().image.cgImage, active() else { return nil }
        guard let view = ProfileImage(image, handle: task.handle, inFeed: feed),
              (feed ? (view.posts || (!view.authors.isEmpty && view.heart() != nil)) : view.header != nil) else { continue }
        source = screen
        return active() ? view : nil
      }
      return nil
    }
    var diagnostics = false
    func grid() -> [Entry]? {
      guard let (frame, nodes) = snapshot() else { return nil }
      let top = nodes.filter { $0.frame.midY < frame.minY + 0.22 * frame.height }
      if !diagnostics {
        print("Profile observation: nodes=\(nodes.count) labels=\(nodes.filter { !$0.label.isEmpty }.count)")
        diagnostics = true
      }
      visual = nil
      if !nodes.contains(where: { [.cell,.button].contains($0.elementType) &&
          $0.frame.width > frame.width * 0.28 && $0.frame.width < frame.width * 0.36 }) {
        guard let view = capture(), let title = view.header else { return nil }
        guard let tiles = view.tiles() else { print("Profile image: grid not resolved"); return nil }
        header = title.applying(CGAffineTransform(scaleX: frame.width / 390, y: frame.width / 390))
        visual = view
        return tiles.map { Entry(label: $0.0, frame: $0.1) }
      }
      guard let title = top.first(where: { heading in
        let badge = top.contains { node in
          node.label.lowercased() == "verified" && node.frame != heading.frame &&
            node.frame.intersects(heading.frame.insetBy(dx: -32, dy: -8))
        }
        return [task.handle,"@"+task.handle].contains(heading.label.lowercased()) ||
          task.matchesHeader(heading.label, adjacentBadge: badge)
      }) else { return nil }
      header = title.frame
      var cells = [Entry]()
      for node in nodes {
        guard [.button, .cell].contains(node.elementType), node.isEnabled, frame.contains(node.frame) else { continue }
        let width: CGFloat = node.frame.width / frame.width
        guard width > 0.28, width < 0.36, node.frame.height > node.frame.width * 0.85 else { continue }
        let title = node.label.lowercased()
        guard ["photo", "video", "reel", "carousel"].contains(where: { title.hasPrefix($0) }) else { continue }
        cells.append(Entry(label: node.label, frame: node.frame))
      }
      cells.sort { a, b in
        if a.frame.minY == b.frame.minY { return a.frame.minX < b.frame.minX }
        return a.frame.minY < b.frame.minY
      }
      guard Set(cells.map(\.label)).count == cells.count else { return nil }
      return cells
    }
    func sameGrid(_ a: [String]?, _ b: [String]) -> Bool {
      guard let a, !a.isEmpty, !b.isEmpty else { return false }
      if a == b { return true }
      guard visual != nil, a.count == b.count else { return false }
      for (left,right) in zip(a,b) {
        guard left.hasPrefix("image-"), right.hasPrefix("image-") else { return false }
        let x = left.dropFirst(6).split(separator:".").compactMap { Int($0) }
        let y = right.dropFirst(6).split(separator:".").compactMap { Int($0) }
        guard x.count == 49, y.count == 49,
              zip(x,y).reduce(0, { $0 + abs($1.0-$1.1) }) < 45 else { return false }
      }
      return true
    }
    func checkpointResult(_ labels: [String], known: [String]) -> [String:JSONValue] {
      guard active(), !labels.isEmpty, sameGrid(grid()?.map(\.label),labels), active() else { return result("changed") }
      var crop: String?
      if visible == "header", known.isEmpty, let rect = header, rect.width < 300, rect.height < 65,
         rect.height > 8, rect.width > 10, active() {
        let shot = source?.screenshot().image ?? app.screenshot().image
        guard active() else { return result("changed") }
        let box = rect.insetBy(dx: -30, dy: -8).intersection(CGRect(origin:.zero, size: shot.size))
        if let cg = shot.cgImage, !box.isEmpty, app.frame.width > 0 {
          let scale = CGFloat(cg.width) / app.frame.width
          if let pixels = cg.cropping(to: box.applying(CGAffineTransform(scaleX: scale, y: scale)).integral),
             let jpeg = UIImage(cgImage: pixels).jpegData(compressionQuality: 0.8), jpeg.count < 32500,
             sameGrid(grid()?.map(\.label),labels), let fresh = header, rect.intersects(fresh) {
            crop = jpeg.base64EncodedString()
          }
        }
      }
      if visible == "header", known.isEmpty, crop == nil { return result("changed") }
      guard active() else { return result("changed") }
      let id = UUID()
      moot.activate()
      guard moot.wait(for: .runningForeground, timeout: 2), authorized() else { return result("blocked") }
      session = Session(task: task, owner: owner, proof: id, grid: labels, known: known,
        progress: ProfileProgress(checked: checked, liked: liked),
        expires: .now + .seconds(checked == 0 ? 60 : 8))
      var response = result(checked == 0 ? "profileEvidence" : "checkpoint")
      response["proof"] = .string(id.uuidString)
      response["handle"] = .string(task.handle)
      if let crop { response["headerJPEG"] = .string(crop) }
      return response
    }
    func runFeed(_ state: Session, first: [Int]? = nil) -> [String:JSONValue] {
      var seen = state.feed
      var resume = !seen.isEmpty
      func allowed() -> Bool { active() && state.expires > .now && (currentFeed != nil || proof == state.proof) }
      func observe() -> ProfileImage? {
        for pass in 0..<3 {
          guard allowed() else { return nil }
          if let view = capture(feed:true), allowed() {
            // Instagram can briefly render a scaled transition frame after activation.
            if view.heart() != nil || pass == 2 { return view }
          }
          if pass < 2 { Thread.sleep(forTimeInterval:0.22) }
        }
        return nil
      }
      func move(_ distance: CGFloat, in view: ProfileImage) -> Bool {
        guard allowed() else { return false }
        let h = CGFloat(view.h)
        let from = distance > 0 ? h-112 : 150
        let to = max(105,min(h-55,from-distance))
        let a = app.coordinate(withNormalizedOffset: CGVector(dx: 0.56, dy: from/h))
        let b = app.coordinate(withNormalizedOffset: CGVector(dx: 0.56, dy: to/h))
        a.press(forDuration: 0.08, thenDragTo: b, withVelocity: XCUIGestureVelocity(rawValue: 490), thenHoldForDuration: 0.34)
        Thread.sleep(forTimeInterval: 0.53)
        return allowed()
      }
      func similar(_ a: [Int], _ b: [Int], _ limit: Int = 16) -> Bool {
        a.count == b.count && !a.isEmpty && zip(a,b).reduce(0) { $0 + abs($1.0-$1.1) } < a.count*limit
      }
      while checked < task.count, allowed() {
        guard var view = observe() else { return result("lostPost") }
        // A drag can land part-way through the previous caption. Use the
        // visible next byline, never a fixed second swipe.
        for _ in 0..<4 {
          if view.heart() != nil { break }
          guard view.posts else { break }
          let delta = view.authors.first.map { max(60, min($0-120, 475)) } ?? 115
          guard move(delta, in: view), let aligned = observe() else { break }
          view = aligned
        }
        // During deceleration the whole toolbar can move while staying on
        // the same post. Reacquire the row after it rests, before any tap.
        var stable = false
        for _ in 0..<4 {
          guard let a = view.heart(), let signature = view.media(a), let newer = observe() else { break }
          view = newer
          if let b = newer.heart(), let next = newer.media(b), a.filled == b.filled,
             abs(a.center.y-b.center.y) <= 3, (similar(signature,next) || (view.posts && newer.posts)) { stable = true; break }
        }
        guard stable, let heart = view.heart(), let media = view.media(heart) else { return result("noHeart") }
        print("Profile action row x=\(Int(heart.center.x)) y=\(Int(heart.center.y)) filled=\(heart.filled)")
        var confirmed = view
        if resume {
          guard let last = seen.last, heart.filled, similar(media,last) else { return result("changed") }
          resume = false
        } else {
          if checked == 0, let first, !similar(media,first,28) { return result("changed") }
          guard !seen.contains(where: { similar(media,$0,7) }), allowed() else { return result("changed") }
          if !heart.filled {
            let center = heart.center
            guard !XCUIApplication(bundleIdentifier:"com.apple.springboard").alerts.firstMatch.exists, allowed() else { return result("blocked") }
            guard let final = observe(), let row = final.heart(), !row.filled,
                  abs(row.center.y-center.y) < 3, allowed() else { return result("changed") }
            app.coordinate(withNormalizedOffset: CGVector(dx: row.center.x/390, dy: row.center.y/CGFloat(final.h))).tap()
            // Instagram briefly animates a heart over the photo. Check the
            // toolbar and media after it clears; never toggle the heart.
            var verified: ProfileImage?
            for _ in 0..<3 {
              Thread.sleep(forTimeInterval: 0.42)
              guard let after = observe(), let red = after.heart(), red.filled,
                    abs(red.center.y-center.y)<5, let sample = after.media(red),
                    (similar(media,sample) || (view.posts && after.posts)) else { continue }
              verified = after
              break
            }
            guard let after = verified else { return result("uncertain") }
            confirmed = after
            liked += 1
          }
          seen.append(media)
          checked += 1
          print("Profile feed checked=\(checked) new=\(liked)")
          if checked == task.count { return result("finished") }
          if currentFeed == nil && (ContinuousClock.now >= checkpoint || checked-state.progress.checked >= 2) {
            guard allowed() else { return result("blocked") }
            let id = UUID()
            moot.activate()
            guard moot.wait(for: .runningForeground, timeout: 2), authorized() else { return result("blocked") }
            session = Session(task: task, owner: owner, proof: id, grid: [], known: [],
                              progress: ProfileProgress(checked:checked, liked:liked),
                              expires: .now + .seconds(20), feed: seen)
            var response = result("checkpoint")
            response["proof"] = .string(id.uuidString)
            response["handle"] = .string(task.handle)
            return response
          }
        }
        // Keep the feed open. Move the next author row just below the navigation bar.
        let target: CGFloat = 145
        if let next = confirmed.authors.first(where: { $0 > heart.center.y+45 }) {
          guard move(next-target, in:confirmed) else { return result("blocked") }
        } else {
          let step = max(150,heart.center.y-95)
          guard move(step, in:confirmed) else { return result("noNextAuthor") }
        }
      }
      return result("stopped")
    }
    if let progress = currentFeed {
      guard progress.checked >= 0, progress.checked < task.count, progress.liked >= 0, progress.liked <= progress.checked,
            let feed = capture(feed:true), feed.posts, feed.heart() != nil
      else { return result("wrongFeed") }
      checked = progress.checked
      liked = progress.liked
      return runFeed(Session(task:task, owner:owner, proof:UUID(), grid:[], known:[],
        progress:progress, expires:.now + .seconds(85)))
    }
    if let previous, proof != nil, !previous.feed.isEmpty {
      Thread.sleep(forTimeInterval: 0.3)
      return runFeed(previous)
    }
    // Allow a slow profile deep link to settle. Never act on a partially loaded grid.
    var first: [Entry]?
    for _ in 0..<6 {
      guard active() else { return result("blocked") }
      Thread.sleep(forTimeInterval: 0.35)
      first = grid()
      if let first, !first.isEmpty || task.count == 0 { break }
    }
    guard let first else { return result("noProfile") }
    if task.count == 0 { return result("profile") }
    let labels = first.map(\.label)
    if proof == nil {
      guard !labels.isEmpty else { return result("noGrid") }
      return checkpointResult(labels, known: [])
    }
    guard let previous, !labels.isEmpty, sameGrid(previous.grid,labels), previous.known.count == checked,
          previous.expires > .now else { return result("changed") }
    var entries = first
    var known = previous.known
    var offset = checked == 0 ? 0 : known.firstIndex(of: labels[0]) ?? -1
    guard offset >= 0, checked >= offset, checked - offset <= labels.count,
          known.dropFirst(offset).elementsEqual(labels.prefix(checked - offset)) else { return result("changed") }
    while checked < task.count && active() {
      if checked > previous.progress.checked && ContinuousClock.now >= checkpoint {
        return checkpointResult(entries.map(\.label), known: known)
      }
      if checked == offset + entries.count {
        guard grid()?.map(\.label) == entries.map(\.label), active() else { break }
        // Move one row, preserving a visible row for the overlap check.
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.78))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.48))
        guard active() else { break }
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.15)
        Thread.sleep(forTimeInterval: 0.5)
        guard let next = grid(), let nextOffset = ProfileProgress.offset(known: known, page: next.map(\.label)) else { break }
        offset = nextOffset
        entries = next
      }
      guard entries.indices.contains(checked - offset) else { break }
      let entry = entries[checked - offset]
      guard !known.contains(entry.label) else { break }
      if let profile = visual {
        guard let current = grid(), sameGrid(current.map(\.label),labels), current.first?.frame == entry.frame, active() else {
          return result("changed")
        }
        app.coordinate(withNormalizedOffset: CGVector(dx: entry.frame.midX/390, dy: entry.frame.midY/CGFloat(profile.h))).tap()
        Thread.sleep(forTimeInterval: 0.45)
        return runFeed(previous, first: profile.signature(entry.frame))
      }
      let tile = app.descendants(matching: .any).matching(NSPredicate(
        format: "label == %@ AND elementType IN %@", entry.label,
        [XCUIElement.ElementType.button, .cell].map { NSNumber(value: $0.rawValue) }))
      guard tile.count == 1, tile.element.isHittable, tile.element.frame == entry.frame,
        grid()?.map(\.label) == entries.map(\.label), active() else { break }
      tile.element.tap()
      Thread.sleep(forTimeInterval: 0.35)
      func heart() -> XCUIElementSnapshot? {
        guard let (frame, nodes) = snapshot(post: entry.label) else { return nil }
        var matches = [XCUIElementSnapshot]()
        for cell in nodes where cell.elementType == .cell {
          // Accept wrapper views, but never borrow evidence from a nested post.
          var stack = cell.children, content = [XCUIElementSnapshot]()
          while let item = stack.popLast() {
            guard item.elementType != .cell else { continue }
            if blocked.contains(item.elementType) { return nil }
            stack += item.children
            if !item.frame.isEmpty, cell.frame.contains(item.frame) { content.append(item) }
          }
          guard content.contains(where: { $0.label == entry.label }) else { continue }
          let authors = content.filter {
            [.staticText, .button].contains($0.elementType) &&
              ([task.handle, "@"+task.handle].contains($0.label.lowercased()) ||
                task.matchesHeader($0.label, adjacentBadge: false))
          }
          let controls = content.filter { $0.elementType == .button && ["Like","Unlike"].contains($0.label) }
          guard authors.count == 1, controls.count == 1, let control = controls.first,
            control.isEnabled, frame.contains(control.frame) else { return nil }
          matches.append(control)
        }
        return matches.count == 1 ? matches.first : nil
      }
      guard let button = heart() else { break }
      if button.label == "Like" && !button.isSelected {
        let owners = postCells(entry.label)
        let hits = owners.descendants(matching: .button).matching(
          NSPredicate(format: "label == 'Like' AND selected == NO AND enabled == YES"))
        guard owners.count == 1, hits.count == 1, hits.element.frame == button.frame,
          hits.element.isHittable, let fresh = heart(), fresh.label == "Like",
          fresh.frame == button.frame, !fresh.isSelected, active() else { break }
        hits.element.tap()
        Thread.sleep(forTimeInterval: 0.3)
        guard heart()?.label == "Unlike" else { return result("uncertain") }
        liked += 1
      } else if button.label != "Unlike" { break }
      known.append(entry.label)
      checked += 1
      if checked == task.count { return result("finished") }
      let back = app.navigationBars.buttons["Back"]
      guard back.exists, back.isHittable, active() else { break }
      back.tap()
      Thread.sleep(forTimeInterval: 0.25)
    }
    return result("stopped")
  }
}

private struct ProfileImage {
  let h: Int
  let pixels: [UInt8]
  let names: [CGRect]
  let posts: Bool
  init?(_ image: CGImage, handle: String, inFeed: Bool = false) {
    let height = 390 * image.height / max(image.width, 1)
    guard (650...960).contains(height) else { return nil }
    var bytes = [UInt8](repeating: 0, count: height * 390 * 4)
    let ok = bytes.withUnsafeMutableBytes { raw -> Bool in
      guard let c = CGContext(data: raw.baseAddress, width: 390, height: height, bitsPerComponent: 8,
        bytesPerRow: 1560, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return false }
      c.draw(image, in: CGRect(x: 0, y: 0, width: 390, height: height))
      return true
    }
    guard ok else { return nil }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    request.minimumTextHeight = 0.009
    request.regionOfInterest = CGRect(x: 0, y: 0, width: 1, height: 1)
    do { try VNImageRequestHandler(cgImage: image).perform([request]) } catch { return nil }
    var titles = [CGRect](), post = false
    for line in request.results ?? [] {
      guard let word = line.topCandidates(1).first, word.confidence >= 0.7 else { continue }
      let text = word.string.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
      let token = String(text.prefix(while: { $0.isLetter || $0.isNumber || "@._".contains($0) }))
      var b = line.boundingBox
      if token != text, token == handle || token == "@"+handle {
        guard let r = word.string.range(of: token, options: [.caseInsensitive, .anchored]),
              let box = try? word.boundingBox(for:r) else { continue }
        b = box.boundingBox
      }
      let regionHeight = request.regionOfInterest.height * CGFloat(height)
      let rect = CGRect(x: b.minX * 390, y: (1-b.maxY) * regionHeight,
                        width: b.width * 390, height: b.height * regionHeight)
      if text == "posts", rect.midY < 110 { post = true }
      if inFeed, (45...65).contains(rect.minX), rect.midY > 95, text.contains(" and ") {
          titles.append(rect)
      }
      if token == handle || token == "@"+handle {
        if (95...210).contains(rect.minX), rect.midY > 105 {
          titles.append(CGRect(x:50,y:rect.minY,width:rect.width,height:rect.height))
        } else { titles.append(rect) }
      }
      else if rect.midY > 94, rect.midY < CGFloat(height)-30,
              text.split(whereSeparator: { !$0.isLetter && !$0.isNumber && $0 != "_" && $0 != "." }).contains(Substring(handle)),
              (text.contains("and ") || (95...210).contains(rect.minX) && token == handle) {
        titles.append(CGRect(x:50,y:rect.minY,width:rect.width,height:rect.height))
      }
    }
    guard !titles.isEmpty || (inFeed && post) else {
      let sample = stride(from: 0, to: bytes.count, by: 100).map { Int(bytes[$0]) }
      print("Profile video: lines=\(request.results?.count ?? 0) range=\((sample.max() ?? 0)-(sample.min() ?? 0)) unmatched")
      return nil
    }
    print("Profile video: title positions=\(titles.map { $0.integral }) posts=\(post)")
    h = height
    pixels = bytes
    names = titles
    posts = post
  }
  func rgb(_ x: Int, _ y: Int) -> (Int,Int,Int) {
    let i = 4 * (390 * y + x)
    return (Int(pixels[i]), Int(pixels[i+1]), Int(pixels[i+2]))
  }
  func light(_ x: Int, _ y: Int) -> Int {
    let (r,g,b) = rgb(x,y)
    return (r+g+b)/3
  }
  var header: CGRect? {
    guard !posts else { return nil }
    return names.first { (35...105).contains($0.midY) }
  }
  func tiles() -> [(String,CGRect)]? {
    // Use the active grid tab underline, not the brightness of the photos.
    for y in 115..<(h-176) {
      let a = light(34,y)
      guard abs(a-light(34,y-3)) > 140, abs(a-light(112,y)) > 140,
        (19...78).allSatisfy({ abs(light($0,y)-a) < 36 }),
        abs(light(11,y)-a) > 100, abs(light(89,y)-a) > 100 else { continue }
      let start = y+3
      var tiles = [(String,CGRect)]()
      for row in 0..<4 where start+row*174+171 < h-10 {
        let top = start + row*174
        for col in 0..<3 {
          let rect = CGRect(x: col*130, y: top, width: 130, height: 173)
          let values = signature(rect)
          if (values.max() ?? 0) - (values.min() ?? 0) < 10 { break }
          tiles.append(("image-" + values.map { String($0/12) }.joined(separator:"."), rect))
        }
        if tiles.count != (row+1)*3 { break }
      }
      if tiles.count >= 3, Set(tiles.map { $0.0 }).count == tiles.count {
        print("Profile grid at \(start) count=\(tiles.count)")
        return tiles
      }
    }
    func seam(_ y: Int) -> Bool {
      for x in [130,260] {
        guard (x-1...x+1).contains(where: { i in
          let v = light(i,y)
          return (v < 30 || v > 225) && abs(light(i-7,y)-v) > 22 && abs(light(i+7,y)-v) > 22
        }) else { return false }
      }
      return true
    }
    let edges = (0..<h).map(seam)
    var out = [(String,CGRect)]()
    for y in 105..<(h-222) where edges[y] {
      if let last = out.last, y < Int(last.1.maxY)+1 { continue }
      guard edges[y..<y+160].filter({ $0 }).count > 30 else { continue }
      let limit = min(h-51,y+181)
      guard let end = (y+157..<limit).first(where: { j in
        let row = stride(from: 5, to: 385, by: 7).map { light($0,j) }
        return (row.max() ?? 255) - (row.min() ?? 0) < 14
      }) else { continue }
      for col in 0..<3 {
        let rect = CGRect(x: 130*col, y: y, width: 130, height: end-y)
        let samples = signature(rect)
        guard (samples.max() ?? 0) - (samples.min() ?? 0) > 55 else { return nil }
        out.append(("visual-" + samples.map { String($0/8) }.joined(separator: "."),rect))
      }
    }
    guard !out.isEmpty, Set(out.map { $0.0 }).count == out.count else { return nil }
    return out
  }
  func signature(_ rect: CGRect) -> [Int] {
    var values = [Int]()
    for j in -3...3 {
      for i in -3...3 {
        let x = Int(rect.midX + CGFloat(i)*rect.width/9)
        let y = Int(rect.midY + CGFloat(j)*rect.width/9)
        values.append(light(x,y))
      }
    }
    return values
  }
  struct Heart: Equatable {
    let center: CGPoint
    let filled: Bool
  }
  var authors: [CGFloat] {
    names.filter { (43...67).contains($0.minX) && $0.midY > 92 }.map(\.midY).sorted()
  }
  func media(_ heart: Heart) -> [Int]? {
    let y = authors.first(where: { heart.center.y-$0 >= 300 }) ?? 92
    return signature(CGRect(x:0,y:y+25,width:390,height:heart.center.y-y-51))
  }
  func heart() -> Heart? {
    guard posts || !authors.isEmpty else { return nil }
    var candidates = [Heart]()
    for y in 335..<(h-29) {
      for x in 20...29 {
        let background = light(x-15,y)
        guard background < 36 || background > 224 else { continue }
        func ink(_ dx: Int, _ dy: Int) -> Bool {
          abs(light(x+dx,y+dy)-background) > 95
        }
        func red(_ dx: Int, _ dy: Int) -> Bool {
          let (r,g,b) = rgb(x+dx,y+dy)
          return r > 175 && r-g > 90 && r-b > 70
        }
        let filled = red(0,0)
        func mark(_ dx: Int, _ dy: Int) -> Bool {
          filled ? red(dx,dy) : ink(dx,dy)
        }
        guard !ink(0,-11), !ink(0,13), !ink(-14,0), !ink(14,0),
          !ink(-9,8), !ink(9,8), !ink(0,-9),
          mark(-6,-9), mark(6,-9), mark(-11,-3), mark(11,-3),
          mark(-6,5), mark(6,5), mark(0,10), filled || !ink(0,0) else { continue }
        // Require the neighboring comment bubble and the right-hand
        // bookmark on this same row. A red emoji in a caption is irrelevant.
        func strokes(_ range: ClosedRange<Int>) -> Int {
          var count = 0
          for i in range {
            for j in -11...11 where abs(light(i,y+j)-background)>88 { count += 1 }
          }
          return count
        }
        guard strokes(50...79) > 35, strokes(351...378) > 35 else { continue }
        candidates.append(Heart(center: CGPoint(x:x,y:y),filled:filled))
      }
    }
    // The filled glyph animates and may settle between pixel rows. Check the
    // red surface only in the left action slot, alongside both toolbar controls.
    if candidates.isEmpty {
      for y in 335..<(h-29) {
        func red(_ x: Int, _ j: Int) -> Bool {
          let (r,g,b) = rgb(x,j)
          return r > 170 && r-g > 80 && r-b > 65
        }
        guard red(24,y), red(17,y), red(31,y), red(24,y+5),
              red(18,y-5), red(30,y-5), !red(24,y+12), !red(24,y-13) else { continue }
        let base = light(7,y)
        guard base < 40 || base > 220 else { continue }
        func neighbor(_ start: Int, _ end: Int) -> Bool {
          var ink = 0
          for x in start...end {
            for j in -11...11 where abs(light(x,y+j)-base) > 88 { ink += 1 }
          }
          return ink > 35
        }
        if neighbor(50,79), neighbor(351,378) {
          return Heart(center:CGPoint(x:24,y:y),filled:true)
        }
      }
    }
    guard let first = candidates.first, candidates.allSatisfy({
      $0.filled == first.filled && abs($0.center.y-first.center.y) < 4 && abs($0.center.x-first.center.x) < 4
    }) else { return nil }
    return first
  }
}
