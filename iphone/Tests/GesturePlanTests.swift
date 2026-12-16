import XCTest
@testable import MootLab

final class GesturePlanTests: XCTestCase {
  let app = GestureApp(name:"Example",bundle:"org.example.demo")
  let a = DemoGesture.Point(x:0.4,y:0.8)
  let b = DemoGesture.Point(x:0.4,y:0.25)
  let key = Data(repeating:2,count:32)
  func proof(_ target:String) -> GestureProof {
    GestureProof(width:390,height:844,context:["first","second"],control:target,patch:Data(repeating:30,count:144))
  }
  func testGestureValidation() {
    for kind:DemoGesture.Kind in [.tap,.doubleTap,.hold,.drag] {
      XCTAssertTrue(DemoGesture(kind:kind,start:a,end:kind == .drag ? b:a,milliseconds:kind == .hold || kind == .drag ? 600:0).valid)
    }
    XCTAssertFalse(DemoGesture(kind:.drag,start:a,end:a,milliseconds:90).valid)
    XCTAssertFalse(DemoGesture(kind:.drag,start:a,end:.init(x:1.5,y:0.2),milliseconds:500).valid)
    XCTAssertFalse(GestureApp(name:"System",bundle:"com.apple.springboard").valid)
  }
  func testRestorationAndTamperRejection() throws {
    let op = DemoGesture(kind:.tap,start:a,end:a,milliseconds:0)
    let step = try GestureStep(app:app,action:op,before:proof("one"),after:proof("two"),seal:Data()).signed(key)
    let routine = GestureRoutine(id:UUID(),name:"Read news",steps:[step,step])
    let loaded = try JSONDecoder().decode(GestureRoutine.self,from:JSONEncoder().encode(routine))
    XCTAssertEqual(routine,loaded)
    XCTAssertTrue(loaded.steps.allSatisfy{$0.verified(key)})
    XCTAssertFalse(step.verified(Data(repeating:3,count:32)))
    XCTAssertFalse(GestureStep(app:app,action:op,before:step.after,after:step.before,seal:step.seal).verified(key))
    XCTAssertFalse(step.before.matches(step.after))
    XCTAssertTrue(step.before.matches(proof("one")))
  }
}
