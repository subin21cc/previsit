/**
 * 실험 로그 구글 시트 백업 (Google Apps Script)
 *
 * 1) 새 구글 시트 → 확장 프로그램 → Apps Script → 이 코드를 붙여 넣고 저장
 * 2) 배포 → 새 배포 → 유형: 웹 앱, 실행 사용자: 나, 액세스 권한: 모든 사용자 → 배포
 * 3) 나온 웹 앱 URL 을 서버 환경 변수 SHEETS_WEBHOOK_URL 에 넣는다
 * 4) 실험이 끝나면 시트를 CSV 로 내려받아
 *    .venv/bin/python scripts/score_experiment.py --import 내려받은.csv
 */
function doPost(e) {
  var body = JSON.parse(e.postData.contents);
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(["received_at", "participant", "type", "case_id", "event_json"]);
  }
  var ev = body.event || {};
  sheet.appendRow([new Date(), body.participant, ev.type || "", ev.case_id || "", JSON.stringify(ev)]);
  return ContentService.createTextOutput(JSON.stringify({ ok: true })).setMimeType(ContentService.MimeType.JSON);
}
