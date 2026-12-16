import XCTest
@testable import MootCore
final class AppKnowledgeTests: XCTestCase {
  func testOldLessonsSurviveReload() throws {
    var book = AppKnowledge()
    XCTAssertTrue(book.remember("Tap practice", for:"Duolingo",now:Date(timeIntervalSince1970:1)))
    XCTAssertFalse(book.remember("password is secret",for:"Duolingo"))
    let restored = try JSONDecoder().decode(AppKnowledge.self,from:JSONEncoder().encode(book))
    XCTAssertEqual(restored.recall("DUOLINGO"),["Tap practice"])
    XCTAssertTrue(restored.recall("Notion").isEmpty)
  }
  func testNameAndStoreIdentity() throws {
    XCTAssertEqual(AppKnowledge.appName("Open Duolingo and learn French"),"duolingo")
    XCTAssertEqual(AppKnowledge.appName("Find a course in New Applet"),"new applet")
    XCTAssertNil(AppKnowledge.appName("open https://foo.bar/"))
    let row = #"{"trackName":"Duolingo: Language","bundleId":"example.demo","version":"1","screenshotUrls":[]}"#
    func match(_ rows:String) throws -> StoreApp? {
      try StoreApp.match(Data(("{\"results\":[" + rows + "]}").utf8), name:"duolingo")
    }
    XCTAssertNotNil(try match(row))
    XCTAssertNil(try match(row + "," + row))
  }
}
