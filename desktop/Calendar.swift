import EventKit
import Foundation

// A JSON-only EventKit bridge. No AppleScript, shell interpolation or background listener.
typealias Object = [String: Any]

struct Failure: Error {
  let message: String
  let uncertain: Bool
  init(_ message: String, uncertain: Bool = false) {
    self.message = message
    self.uncertain = uncertain
  }
}

func iso(_ value: Date) -> String {
  ISO8601DateFormatter().string(from: value)
}

func timestamp(_ raw: Any?) throws -> Date {
  let str = raw as? String ?? ""
  let iso8601 = ISO8601DateFormatter()
  if let date = iso8601.date(from: str) { return date }
  iso8601.formatOptions.insert(.withFractionalSeconds)
  guard let date = iso8601.date(from: str) else { throw Failure("日期格式不可用") }
  return date
}

func state() -> String {
  switch EKEventStore.authorizationStatus(for: .event) {
  case .fullAccess: return "full"
  case .notDetermined: return "new"
  case .writeOnly: return "limited"
  default: return "denied"
  }
}

func canMove(_ event: EKEvent) -> Bool {
  guard let c = event.calendar else { return false }
  return c.allowsContentModifications && !event.isAllDay && !event.hasRecurrenceRules
    && !event.hasAttendees && event.organizer == nil && !event.isDetached
    && event.status != .canceled && event.endDate.timeIntervalSince(event.startDate) <= 86_400
}

func describe(_ event: EKEvent) -> Object {
  [
    "id": event.eventIdentifier ?? "", "title": String((event.title ?? "未命名").prefix(300)),
    "calendar": event.calendar.title, "calendar_id": event.calendar.calendarIdentifier,
    "start": iso(event.startDate), "end": iso(event.endDate), "all_day": event.isAllDay,
    "version": event.lastModifiedDate.map { $0.timeIntervalSince1970 } ?? 0,
    "busy": event.availability != .free && event.status != .canceled, "editable": canMove(event),
  ]
}

func existing(_ store: EKEventStore, _ input: Object) throws -> EKEvent {
  guard let old = input["before"] as? Object, let key = old["id"] as? String,
    !key.isEmpty, let event = store.event(withIdentifier: key), canMove(event),
    NSDictionary(dictionary: describe(event)).isEqual(to: old)
  else {
    throw Failure("日程已改变，或是共享、受邀、重复及只读日程，请重新查看。")
  }
  return event
}

func run(_ input: Object) async throws -> Object {
  let cmd = input["action"] as? String ?? ""
  if cmd == "self-test" {
    let value = try timestamp("2026-02-01T08:00:00.000+08:00")
    return ["ok": iso(value) == "2026-02-01T00:00:00Z"]
  }
  if cmd == "status" { return ["authorization": state()] }
  let store = EKEventStore()
  if cmd == "request" {
    if state() == "new" || state() == "limited" {
      _ = try await store.requestFullAccessToEvents()
    }
    return ["authorization": state()]
  }
  guard state() == "full" else { throw Failure("请在系统设置的隐私与安全性中允许 Pilo 访问日历。") }
  if cmd == "day" || cmd == "busy" {
    let from = try timestamp(input["start"])
    let until = try timestamp(input["end"])
    guard until > from, until.timeIntervalSince(from) <= 94_000 else { throw Failure("只能查看一天的日程") }
    let filter = store.predicateForEvents(withStart: from, end: until, calendars: nil)
    let events = store.events(matching: filter).filter { $0.status != .canceled }
    if cmd == "busy" {
      return [
        "busy": events.contains {
          !$0.isAllDay && $0.availability != .free && $0.startDate <= from && $0.endDate > from
        }
      ]
    }
    let calendars: [Object] = store.calendars(for: .event).filter { $0.allowsContentModifications }
      .map { ["id": $0.calendarIdentifier, "title": $0.title, "account": $0.source.title] }
    return [
      "events": Array(events.prefix(300)).map(describe), "calendars": calendars,
      "default_id": store.defaultCalendarForNewEvents?.calendarIdentifier ?? "",
      "truncated": events.count > 300,
    ]
  }
  if cmd == "remove-created" {
    let event = try existing(store, input)
    let identifier = event.eventIdentifier ?? ""
    try store.remove(event, span: .thisEvent, commit: true)
    store.reset()
    if store.event(withIdentifier: identifier) != nil {
      throw Failure("尚未核对移除结果，请检查日历。", uncertain: true)
    }
    return ["removed": true]
  }
  guard cmd == "create" || cmd == "move" else { throw Failure("未知操作") }
  let start = try timestamp(input["start"])
  let end = try timestamp(input["end"])
  guard end > start, end.timeIntervalSince(start) <= 86_400 else { throw Failure("请核对开始和结束时间") }
  let event: EKEvent
  if cmd == "move" {
    event = try existing(store, input)
  } else {
    guard let key = input["calendar_id"] as? String,
      let target = store.calendar(withIdentifier: key),
      target.allowsContentModifications, target.title == input["calendar"] as? String,
      let title = input["title"] as? String, !title.isEmpty
    else {
      throw Failure("选中的日历已改变，或不再允许写入。")
    }
    event = EKEvent(eventStore: store)
    event.calendar = target
    event.title = title
  }
  let name = event.title
  event.startDate = start
  event.endDate = end
  do { try store.save(event, span: .thisEvent, commit: true) } catch {
    throw Failure("日历未返回完整结果，请先在系统中核对。", uncertain: true)
  }
  let id = event.eventIdentifier ?? ""
  store.reset()
  guard let saved = store.event(withIdentifier: id), saved.title == name,
    abs(saved.startDate.timeIntervalSince(start)) < 1, abs(saved.endDate.timeIntervalSince(end)) < 1
  else {
    throw Failure("日历已接受请求，回读不一致，请先在日历里核对。", uncertain: true)
  }
  return ["item": describe(saved)]
}

@main
enum CalendarBridge {
  static func main() async {
    var result: Object
    do {
      let data = FileHandle.standardInput.readDataToEndOfFile()
      guard let input = try JSONSerialization.jsonObject(with: data) as? Object else {
        throw Failure("请求格式不正确")
      }
      result = try await run(input)
    } catch let err as Failure {
      result = ["error": err.message, "unknown": err.uncertain]
    } catch {
      result = ["error": "无法完成日历操作。请检查权限、账户和日期。", "unknown": true]
    }
    if let output = try? JSONSerialization.data(withJSONObject: result) {
      FileHandle.standardOutput.write(output)
    }
  }
}
