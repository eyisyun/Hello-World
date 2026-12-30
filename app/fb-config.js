// 퇴근 박살: Firebase 연결 설정
// Firebase 콘솔 > 프로젝트 설정 > 내 앱(웹 앱 </>) > SDK 설정 및 구성 > "구성"에 나오는 값을 붙여 넣으세요.
// 이 값들은 비밀번호가 아니라 앱을 구분하는 주소라서 앱 안에 들어가도 괜찮습니다.
// (데이터 보호는 app/firebase/ 의 보안 규칙이 담당합니다.)
// null 이면 앱의 랭킹/대전 화면에 "곧 열려요"가 표시됩니다.
window.TG_FB_CONFIG = {
  firebase: {
    apiKey: "AIzaSyBbEJWc81wt-wnWZpS85A_4lPxXy13myRg",
    authDomain: "toegeun-baksal.firebaseapp.com",
    databaseURL: "https://toegeun-baksal-default-rtdb.asia-southeast1.firebasedatabase.app",
    projectId: "toegeun-baksal",
    storageBucket: "toegeun-baksal.firebasestorage.app",
    messagingSenderId: "489623915701",
    appId: "1:489623915701:web:2fcbeb0579088c18aec2fc"
  }
};
/* 예시:
window.TG_FB_CONFIG = {
  firebase: {
    apiKey: "AIza...",
    authDomain: "your-project.firebaseapp.com",
    databaseURL: "https://your-project-default-rtdb.asia-southeast1.firebasedatabase.app",
    projectId: "your-project",
    storageBucket: "your-project.firebasestorage.app",
    messagingSenderId: "1234567890",
    appId: "1:1234567890:web:abcdef"
  }
};
*/
