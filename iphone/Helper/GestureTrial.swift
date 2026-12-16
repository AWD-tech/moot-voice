import XCTest
import CryptoKit
import UIKit
import Vision

enum GestureTrial {
  struct View {
    let image: UIImage
    let rect: CGRect
    let nodes: [XCUIElementSnapshot]
    func digest(_ s: String) -> String { Data(SHA256.hash(data:Data(s.utf8)).prefix(12)).base64EncodedString() }
    func proof(_ point: DemoGesture.Point) -> GestureProof? {
      let p = CGPoint(x:rect.minX+rect.width*point.x,y:rect.minY+rect.height*point.y)
      var labels = Set<String>()
      var target: String?
      var area = CGFloat.infinity
      for n in nodes {
        let text = n.identifier.isEmpty ? n.label : n.identifier
        if n.frame.contains(p), n.frame.width*n.frame.height < rect.width*rect.height*0.6 {
          if (n.label+" "+n.identifier).range(of:#"(?i)\b(buy|pay|send|transfer|delete|erase|subscribe|purchase|post|publish|allow|authorize|confirm|install|order|password|unlock|checkout|submit|sign in|share)\b"#,options:.regularExpression) != nil { return nil }
          if !text.isEmpty, n.frame.width*n.frame.height < area {
            target = digest("\(n.elementType.rawValue):\(text):\(n.isSelected)")
            area = n.frame.width*n.frame.height
          }
        }
        if !text.isEmpty, labels.count < 64 {
          labels.insert(digest("\(text):\(n.isSelected):\(Int(n.frame.midY/24))"))
        }
      }
      guard let cg = image.cgImage else { return nil }
      let x = CGFloat(cg.width)*point.x, y = CGFloat(cg.height)*point.y
      let size = CGFloat(cg.width)*0.105
      guard let crop = cg.cropping(to:CGRect(x:x-size/2,y:y-size/2,width:size,height:size)) else { return nil }
      var bytes = [UInt8](repeating:0,count:144)
      guard bytes.withUnsafeMutableBytes({ b -> Bool in
        guard let c = CGContext(data:b.baseAddress,width:12,height:12,bitsPerComponent:8,bytesPerRow:12,
          space:CGColorSpaceCreateDeviceGray(),bitmapInfo:CGImageAlphaInfo.none.rawValue) else {return false}
        c.draw(crop,in:CGRect(x:0,y:0,width:12,height:12)); return true
      }) else {return nil}
      if labels.isEmpty || target == nil {
        let ocr = VNRecognizeTextRequest()
        ocr.recognitionLevel = .accurate
        ocr.minimumTextHeight = 0.005
        ocr.usesLanguageCorrection = false
        try? VNImageRequestHandler(cgImage:cg).perform([ocr])
        for line in ocr.results ?? [] {
          guard let label = line.topCandidates(1).first,label.confidence >= 0.6 else {continue}
          let box = line.boundingBox
          if box.maxY < 0.96 {labels.insert(digest(label.string + String(Int(box.midY*20))))}
          if box.insetBy(dx:-0.008,dy:-0.008).contains(CGPoint(x:point.x,y:1-point.y)) {
            if label.string.range(of:#"(?i)\b(send|post|pay|buy|delete|submit|install|confirm|transfer|publish|subscribe|allow|share|order|unlock)\b"#, options:.regularExpression) != nil {return nil}
            if target == nil {target = digest(label.string)}
          }
        }
      }
      return GestureProof(width:Int(rect.width),height:Int(rect.height),context:labels.sorted(),control:target,patch:Data(bytes))
    }
  }
  static var held: (UUID,String,GestureApp,View,ContinuousClock.Instant)?
  static var chain: (UUID,String,Int,String,ContinuousClock.Instant)?
  static func run(_ op: GestureOperation, owner: String, key: Data, authorized: () -> Bool) -> GestureReceipt {
    func fail(_ reason:String) -> GestureReceipt { GestureReceipt(status:reason) }
    let moot = XCUIApplication(bundleIdentifier:"org.mootvoice.mobile")
    let foreground = moot.state == .runningForeground
    let dest: GestureApp
    let action: DemoGesture?
    var expected: GestureProof?
    var playback: GestureStep?
    let prior = chain
    chain = nil
    let saved = held
    held = nil
    switch op {
    case .preview(let app):
      guard foreground else {return fail("interrupted")}
      dest = app; action = nil
    case .teach(let app,let ticket,let gesture):
      guard foreground,gesture.valid,let saved,saved.0 == ticket,saved.1 == owner,saved.2 == app,saved.4 > .now,
        let proof = saved.3.proof(gesture.start) else {return fail("stale")}
      expected = proof; action = gesture; dest = app
    case .replay(let step,let id,let index,_):
      guard step.verified(key), (0..<16).contains(index) else {return fail("invalid")}
      if index == 0 {guard foreground else {return fail("interrupted")}}
      else {
        guard let prior,prior.0 == id,prior.1 == owner,prior.2 == index,prior.4 > .now,
          XCUIApplication(bundleIdentifier:prior.3).state == .runningForeground else {return fail("interrupted")}
      }
      playback = step; expected = step.before; action = step.action; dest = step.app
    }
    guard dest.valid,authorized() else {return fail("blocked")}
    let app = XCUIApplication(bundleIdentifier:dest.bundle)
    let board = XCUIApplication(bundleIdentifier:"com.apple.springboard")
    func active() -> Bool { authorized() && app.state == .runningForeground && !board.alerts.firstMatch.exists }
    if app.state != .runningForeground { app.activate() }
    guard app.wait(for:.runningForeground,timeout:3),active() else {return fail("unavailable")}
    defer {
      if case .teach = op, active() {moot.activate()}
    }
    func capture() -> View? {
      guard active(),let root = try? app.snapshot(),!root.frame.isEmpty else {return nil}
      var nodes = [XCUIElementSnapshot](), stack = [root]
      while let node = stack.popLast() {
        stack.append(contentsOf:node.children)
        guard root.frame.intersects(node.frame) else {continue}
        if [.alert,.keyboard,.secureTextField,.sheet,.popover,.menu].contains(node.elementType) {return nil}
        if [.button,.link,.staticText,.cell,.image,.switch,.tab,.other].contains(node.elementType) {nodes.append(node)}
      }
      let image = app.screenshot().image
      guard active(),abs(image.size.width/image.size.height-root.frame.width/root.frame.height)<0.02 else {return nil}
      return View(image:image,rect:root.frame,nodes:nodes)
    }
    func preview(_ view: View, _ step:GestureStep?) -> GestureReceipt {
      guard active() else {return fail("interrupted")}
      let scale = min(1,850/max(view.image.size.width,view.image.size.height))
      let size = CGSize(width:view.image.size.width*scale,height:view.image.size.height*scale)
      let format = UIGraphicsImageRendererFormat(); format.scale = 1
      let data = UIGraphicsImageRenderer(size:size,format:format).jpegData(withCompressionQuality:0.78) { _ in
        view.image.draw(in:CGRect(origin:.zero,size:size))
      }
      guard data.count < 400000,active() else {return fail("blocked")}
      let ticket = UUID()
      held = (ticket,owner,dest,view,.now + .seconds(120))
      DispatchQueue.main.asyncAfter(deadline:.now()+120) { if held?.0 == ticket {held = nil} }
      moot.activate()
      return GestureReceipt(status:"preview",ticket:ticket,preview:data,step:step)
    }
    Thread.sleep(forTimeInterval:0.32)
    guard let first = capture() else {return fail("blocked")}
    guard let action,let expected else {return preview(first,nil)}
    guard let before = first.proof(action.start),active() else {return fail("protected")}
    if !expected.matches(before) {
      print("Moot guard count",expected.context.count,before.context.count,Set(expected.context).intersection(before.context).count,"target",expected.control != nil,before.control != nil,expected.control == before.control,"pixel delta",zip(expected.patch,before.patch).reduce(0){$0+abs(Int($1.0)-Int($1.1))}/144)
      return fail("changed")
    }
    let start = app.coordinate(withNormalizedOffset:CGVector(dx:action.start.x,dy:action.start.y))
    let duration = Double(action.milliseconds)/1000
    switch action.kind {
    case .tap: start.tap()
    case .doubleTap: start.doubleTap()
    case .hold: start.press(forDuration:duration)
    case .drag:
      let end = app.coordinate(withNormalizedOffset:CGVector(dx:action.end.x,dy:action.end.y))
      let distance = hypot((action.end.x-action.start.x)*first.rect.width,(action.end.y-action.start.y)*first.rect.height)
      start.press(forDuration:0.05,thenDragTo:end,withVelocity:XCUIGestureVelocity(rawValue:distance/duration),thenHoldForDuration:0)
    }
    for _ in 0..<4 {
      Thread.sleep(forTimeInterval:0.45)
      guard let view = capture(),let after = view.proof(action.start) else {return fail("interrupted")}
      guard after.matches(after), !before.matches(after) else {continue}
      if let playback {
        guard playback.after.matches(after) else {continue}
        if case .replay(_,let id,let index,false) = op {chain = (id,owner,index+1,dest.bundle,.now + .seconds(10))}
        return fail("verified")
      }
      guard let step = try? GestureStep(app:dest,action:action,before:before,after:after,seal:Data()).signed(key) else {return fail("invalid")}
      return preview(view,step)
    }
    return fail("unverified")
  }
}
