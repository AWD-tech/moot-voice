import SwiftUI
import Vision

@MainActor final class GestureCoach: ObservableObject {
  @Published var saved = [GestureRoutine]()
  @Published var draft = [GestureStep]()
  @Published var appName = ""
  @Published var name = ""
  @Published var image: UIImage?
  @Published var status = ""
  @Published var busy = false
  private var target: GestureApp?
  private var ticket: UUID?
  private var epoch = UUID()
  private let file = URL.applicationSupportDirectory.appending(path:"MootGestures.json")
  private var writable = true
  init() {
    if FileManager.default.fileExists(atPath:file.path) {
      do { saved = try JSONDecoder().decode([GestureRoutine].self,from:Data(contentsOf:file)) }
      catch {writable = false; status = "Unlock and reopen Moot to load routines."}
    }
  }
  func clear() {
    epoch = UUID(); image = nil; ticket = nil; target = nil; draft = []
    busy = false; name = ""; status = ""
  }
  func store(_ items:[GestureRoutine]) {
    do {
      guard writable else {throw CocoaError(.fileWriteNoPermission)}
      try FileManager.default.createDirectory(at:file.deletingLastPathComponent(),withIntermediateDirectories:true)
      try JSONEncoder().encode(items).write(to:file,options:[.atomic,.completeFileProtection])
      saved = items
      clear()
    } catch {status = "Couldn’t save routines. Your previous routines are unchanged."}
  }
  func save() {
    let routine = GestureRoutine(id:UUID(),name:name,steps:draft)
    guard routine.valid,!saved.contains(where:{GestureRoutine.key($0.name) == GestureRoutine.key(name)}) else {
      status = "Choose a unique name and record at least one step."; return
    }
    store(saved+[routine])
  }
  func preview(_ session:CalculatorSession) async {
    guard !busy else {return}
    let id = epoch
    let key = GestureRoutine.key(appName)
    busy = true; status = "Finding app…"; image = nil; ticket = nil
    if let known = DeviceApp.launchTarget("open "+key) {
      target = GestureApp(name:known.rawValue,bundle:known.bundle)
    } else {
      let guide = try? await AppResearch.lookup(key)
      guard id == epoch else {return}
      target = guide.map{GestureApp(name:key,bundle:$0.bundle)}
    }
    guard let target,target.valid else {status = "No unique app match. Check the App Store name."; busy = false; return}
    await perform(.preview(target),session)
  }
  func teach(_ gesture:DemoGesture,_ session:CalculatorSession) async {
    guard !busy,let target,let ticket,gesture.valid,draft.count < 16 else {return}
    busy = true; self.ticket = nil; image = nil
    await perform(.teach(target,ticket,gesture),session)
  }
  func replay(_ item:GestureRoutine,_ session:CalculatorSession) async {
    guard !busy,item.valid,saved.contains(item),let first = item.steps.first else {return}
    busy = true; image = nil; ticket = nil
    await perform(.replay(first,run:UUID(),index:0,last:item.steps.count == 1),session,rest:Array(item.steps.dropFirst()))
  }
  private func perform(_ op:GestureOperation,_ session:CalculatorSession,rest:[GestureStep] = []) async {
    let id = epoch
    defer { if id == epoch {busy = false} }
    status = "Checking the screen…"
    do {
      let result = try await session.gesture(op,rest:rest)
      guard epoch == id else {return}
      if result.status == "preview",let data = result.preview,let frame = UIImage(data:data),let ticket = result.ticket {
        if let step = result.step {draft.append(step)}
        self.ticket = ticket; image = frame
        status = "Demonstrate on the preview. Gestures affect the real app."
      } else if result.status == "verified" {status = "Verified every step."}
      else {status = "Stopped (\(result.status)). Check the app before trying again."}
    } catch {if id == epoch {status = "Check App Control and the other app. No automatic retry."}}
  }
}

struct GestureStudio: View {
  @ObservedObject var coach: GestureCoach
  @ObservedObject var session: CalculatorSession
  @State private var double = false
  @State private var started: Date?
  @State private var deleting: GestureRoutine?
  var body: some View {
    Section("Teach gestures") {
      TextField("Installed app name",text:$coach.appName).autocorrectionDisabled()
      Button("Preview app") {Task {await coach.preview(session)}}
        .disabled(coach.busy || coach.appName.isEmpty)
      if !coach.status.isEmpty {Text(coach.status).font(.callout)}
      if let image = coach.image {
        Toggle("Double tap",isOn:$double)
        Image(uiImage:image).resizable().scaledToFit().overlay {
          GeometryReader { geo in
            Color.clear.contentShape(Rectangle()).gesture(DragGesture(minimumDistance:0)
              .onChanged { value in if started == nil {started = value.time} }
              .onEnded { value in
                defer {started = nil}
                let a = DemoGesture.Point(x:value.startLocation.x/geo.size.width,y:value.startLocation.y/geo.size.height)
                let b = DemoGesture.Point(x:value.location.x/geo.size.width,y:value.location.y/geo.size.height)
                let ms = Int(value.time.timeIntervalSince(started ?? value.time)*1000)
                let drag = hypot(b.x-a.x,b.y-a.y) >= 0.015
                let kind:DemoGesture.Kind = drag ? .drag : ms >= 400 ? .hold : double ? .doubleTap : .tap
                let action = DemoGesture(kind:kind,start:a,end:drag ? b:a,milliseconds:drag ? max(ms,80):kind == .hold ? ms:0)
                Task {await coach.teach(action,session)}
              })
          }
        }.privacySensitive()
      }
      ForEach(coach.draft.indices,id:\.self) { i in
        Text(coach.draft[i].app.name + " · " + coach.draft[i].action.title)
      }
      if !coach.draft.isEmpty {
        TextField("Routine name",text:$coach.name)
        Button("Save routine") {coach.save()}.disabled(coach.busy)
      }
      if coach.image != nil || !coach.draft.isEmpty {Button("Discard",role:.destructive){coach.clear()}.disabled(coach.busy)}
      ForEach(coach.saved) { routine in
        DisclosureGroup(routine.name) {
          ForEach(routine.steps.indices,id:\.self) { i in Text(routine.steps[i].app.name+" · "+routine.steps[i].action.title) }
          Button("Run once"){Task {await coach.replay(routine,session)}}.disabled(coach.busy)
          Button("Delete",role:.destructive){deleting = routine}
        }
      }
    }.confirmationDialog("Delete routine?",isPresented:Binding(get:{deleting != nil},set:{if !$0 {deleting = nil}})){
      Button("Delete",role:.destructive){coach.store(coach.saved.filter{$0.id != deleting?.id})}
    }
  }
}

#if DEBUG && os(iOS) && !targetEnvironment(macCatalyst) && !MOOT_SMOKE
extension GestureCoach {
  /// Device-only regression. Only use recognized Clock tab labels, never timer controls.
  func checkClock(_ session:CalculatorSession) async {
    let output = URL.cachesDirectory.appending(path:"gesture-check.txt")
    var lines = ""
    func record(_ s:String) {
      lines += s + "\n"
      try? Data(lines.utf8).write(to:output,options:[.atomic,.completeFileProtection])
    }
    func ready() async -> Bool {
      for _ in 0..<80 {
        if session.available && UIApplication.shared.applicationState == .active {return true}
        try? await Task.sleep(for:.milliseconds(150))
      }
      return false
    }
    record("begin")
    guard await ready() else {record("offline");return}
    appName = "Clock"
    await preview(session)
    record(status)
    func tabs() -> [String:DemoGesture] {
      guard let cg = image?.cgImage else {return [:]}
      let ocr = VNRecognizeTextRequest()
      ocr.recognitionLevel = .accurate
      ocr.minimumTextHeight = 0.006
      ocr.usesLanguageCorrection = false
      try? VNImageRequestHandler(cgImage:cg).perform([ocr])
      var found = [String:DemoGesture]()
      for item in ocr.results ?? [] where item.boundingBox.midY < 0.13 {
        guard let s = item.topCandidates(1).first?.string.lowercased(),
          ["stopwatch","world clock","alarms","timers"].contains(s) else {continue}
        let p = DemoGesture.Point(x:item.boundingBox.midX,y:1-item.boundingBox.midY)
        found[s] = DemoGesture(kind:.tap,start:p,end:p,milliseconds:0)
      }
      return found
    }
    let found = tabs()
    record(found.keys.sorted().joined(separator:","))
    guard let base = found["world clock"],let other = found["stopwatch"],await ready() else {return}
    await teach(base,session)
    record("baseline "+status)
    if image == nil {guard await ready() else {return};await preview(session)}
    draft = []
    for a in [other,base] {
      guard image != nil,await ready() else {return}
      await teach(a,session)
      record("teach "+status)
    }
    guard draft.count == 2,await ready() else {return}
    let demo = GestureRoutine(id:UUID(),name:"Clock regression",steps:draft)
    guard let bytes = try? JSONEncoder().encode(demo),
      let copy = try? JSONDecoder().decode(GestureRoutine.self,from:bytes),copy.valid else {return}
    saved.append(copy)
    defer { saved.removeAll { $0.id == copy.id };clear() }
    await replay(copy,session)
    record("replay "+status)
  }
}
#endif
