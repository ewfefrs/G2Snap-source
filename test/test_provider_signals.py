"""Exercise real observation/lifecycle code on the JVM with data-only Android fakes."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = 'io/github/ewfefrs/g2snap/'
FAKES = {
    'core/Bounds.java': '''package io.github.ewfefrs.g2snap.core;
public final class Bounds {
    private final int top, bottom;
    public Bounds(int t, int b) { top=t; bottom=b; }
    public int getLeft(){return 40;} public int getRight(){return 1040;}
    public int getTop(){return top;} public int getBottom(){return bottom;}
    public int getCenterX(){return 540;} public int getCenterY(){return (top+bottom)/2;}
}''',
    'core/UiNode.java': '''package io.github.ewfefrs.g2snap.core;
public final class UiNode {
    public String text, desc, hint, pkg="com.openai.chatgpt", cls="android.widget.TextView";
    public boolean visible=true, clickable, editable; public UiNode ancestor,parent;
    private final Bounds bounds;
    public UiNode(String value,int y){this(value,y,60);}
    public UiNode(String value,int y,int height){text=value;bounds=new Bounds(y,y+height);}
    public Bounds getBounds(){return bounds;} public String getText(){return text;}
    public String getDesc(){return desc;} public String getHint(){return hint;}
    public String getPackageName(){return pkg;} public String getClassName(){return cls;}
    public String getViewId(){return null;} public boolean getVisible(){return visible;}
    public boolean getEditable(){return editable;} public boolean getClickable(){return clickable;}
    public boolean getEnabled(){return true;} public boolean getScrollable(){return false;}
    public UiNode getParent(){return parent==null?ancestor:parent;}
    public UiNode clickTarget(int depth){UiNode n=this;for(int i=0;n!=null&&i<=depth;i++,n=n.getParent())if(n.clickable)return n;return this;}
}''',
    'core/UiSnapshot.java': '''package io.github.ewfefrs.g2snap.core;
import java.util.*;
public final class UiSnapshot {
    private final List<UiNode> nodes;
    public String topPkg;
    public UiSnapshot(UiNode... n){nodes=Arrays.asList(n);topPkg=n.length==0?null:n[0].getPackageName();}
    public List<UiWindow> getWindows(){return topPkg==null?Collections.emptyList():Arrays.asList(new UiWindow(topPkg));}
    public List<UiNode> getNodes(){return nodes;}
    public int getScreenHeight(){return 2400;} public int getScreenWidth(){return 1080;}
}''',
    'core/UiWindow.java': '''package io.github.ewfefrs.g2snap.core;
public final class UiWindow {private final String pkg;public UiWindow(String p){pkg=p;}public String getPackageName(){return pkg;}}''',
    'core/AnswerWatcher.java': '''package io.github.ewfefrs.g2snap.core;
public final class AnswerWatcher {
    public static final class Sample {
        public Sample(String text,boolean generating,int copies,boolean busy){}
    }
}''',
    'automation/Runner.java': '''package io.github.ewfefrs.g2snap.automation;
public final class Runner {
    public static final class StepFailed extends Exception {
        public StepFailed(String message){super(message);}
    }
}''',
    'automation/FixVision.java': '''package io.github.ewfefrs.g2snap.automation;
public final class FixVision { static void log(Runner runner,String message){} }''',
    'automation/ObservationProbe.java': '''package io.github.ewfefrs.g2snap.automation;
import io.github.ewfefrs.g2snap.core.*;
public final class ObservationProbe {
    private static final String PKG="com.openai.chatgpt";
    private static int checks;
    private static void check(boolean ok,String why){checks++;if(!ok)throw new AssertionError(why);}
    private static UiNode text(String value,int y){return new UiNode(value,y);}
    private static UiNode button(String value,int y){UiNode n=text(value,y);n.clickable=true;return n;}
    private static UiNode input(String value,String hint){UiNode n=text(value,2220);n.editable=true;n.hint=hint;return n;}
    private static ProviderSignals read(UiNode... nodes){return ProviderSignals.read(new UiSnapshot(nodes),PKG,"");}
    private static void controlSignals(){
        ProviderSignals stop=read(button("Остановить",2280),input("Добавить","Добавить"));
        check(stop.visible&&stop.generating,"actual Russian Stop must be busy");
        check(!stop.composerOccupied,"empty field text equal to hint is not a draft");
        check(stop.digest.isEmpty(),"Stop and empty editor must not become answer text");
        ProviderSignals thinking=read(text("Думаю уже 6 минут",700));
        check(thinking.thinking,"static Thinking remains visible activity");
        check(thinking.digest.isEmpty(),"Thinking status must not become an answer");
        UiNode oldHeader=button("reasoning header",680),child=text("Думаю",700);child.ancestor=oldHeader;
        check(!read(oldHeader,child,button("Копировать",900)).thinking,
                "completed clickable reasoning header's child is not active Thinking");
        ProviderSignals copy=read(button("Копировать",950),input("",null));
        check(copy.copies==1&&copy.digest.isEmpty(),"Copy and empty controls cannot supply fresh content");
        check(read(input("draft homework",null)).composerOccupied,"real draft must block completion");
        UiNode foreign=button("Остановить",2280);foreign.pkg="com.other.app";
        check(!read(foreign).visible&&!read(foreign).generating,"other package cannot supply progress");
        UiNode hidden=button("Остановить",2280);hidden.visible=false;
        check(!read(hidden).generating,"hidden control cannot supply progress");
        check(!read(button("Остановить",2500)).generating,"offscreen control cannot supply progress");
        UiNode replyHint=text("",2200);replyHint.desc="Ответить ChatGPT";
        check(read(text("Ответ: 3300 Н",1500),button("Скопировать",1854),replyHint,input("",null)).completedCopy,
                "current ChatGPT composer hint below Copy is not new answer content");
    }
    private static void survey(String mode){
        UiNode answer=text("Ответ: 42",800),copy=button("Скопировать",1000);
        UiNode card=new UiNode("",1938,180),question=text("Нравится стиль общения ассистента?",1974);question.parent=card;
        if(mode.equals("survey-conversation"))question.text="Как вам разговор? Пригодился?";
        UiNode yes=button("",1956),no=button("",1956);yes.parent=card;no.parent=card;
        UiNode yl=text("",1992),nl=text("",1992);yl.desc="Да";nl.desc="Нет";
        UiNode yp=yes,np=no;
        for(int i=0;i<4;i++){UiNode a=text("",1965),b=text("",1965);a.parent=yp;b.parent=np;yp=a;np=b;}
        yl.parent=yp;nl.parent=np;
        if(mode.equals("survey-quote")){yl.parent=null;nl.parent=null;}
        UiNode newer=text(mode.equals("survey-newer-content")?"Новый ещё незавершённый ответ":"",2200);
        ProviderSignals v=read(answer,copy,card,question,yes,no,yl,nl,newer,input("",null));
        if(mode.equals("survey")||mode.equals("survey-conversation")){
            check(v.completedCopy,"post-answer personality survey cannot hide a completed Copy");
            check(v.digest.equals("ответ: 42\\n"),"survey question and deeply nested Yes/No labels are UI, not answer");
        }else check(!v.completedCopy,"a bare quoted question or genuine newer text must still block old Copy");
    }
    // Claude 1.261104.19 (Samsung S23 Ultra, 16.11.2026): footer labels are non-clickable
    // descendants of their buttons, a disclaimer sits below them, the hint is a child of the field.
    private static void claudeFooter(String mode){
        String C="com.anthropic.claude";
        java.util.List<UiNode> all=new java.util.ArrayList<>();
        UiNode answer=text("Ответ: 0,8",1500);all.add(answer);
        String[] labels={"Копировать сообщение","Поделиться","Озвучить","Хороший ответ","Плохой ответ","Повторить сообщение"};
        for(String l:labels){UiNode b=button("",1772),t=text("",1800);t.desc=l;t.ancestor=b;all.add(b);all.add(t);}
        all.add(text("Claude — это ИИ, который может ошибаться.",1938));
        if(mode.equals("claude-newer"))all.add(text("Новый ещё незавершённый абзац",1960));
        UiNode field=input("",null);all.add(field);
        UiNode hint=text("",2122);hint.desc="Зажмите и говорите";hint.ancestor=field;all.add(hint);
        for(UiNode n:all)n.pkg=C;
        ProviderSignals v=ProviderSignals.read(new UiSnapshot(all.toArray(new UiNode[0])),C,"");
        check(v.copies==1,"Claude «Копировать сообщение» is the Copy control, got "+v.copies);
        if(mode.equals("claude-footer")){
            check(v.completedCopy,"disclaimer and field hint below Claude Copy must not hide completion");
            check(v.digest.equals("ответ: 0,8\\n"),"disclaimer/hint are not answer content: "+v.digest);
            check(!v.composerOccupied,"Claude hint is not a draft");
        }else check(!v.completedCopy,"genuine newer text below Copy must still block it");
    }
    private static void currentError(){
        check(read(text("Произошла ошибка сети",700),button("Повторить",820),input("",null)).explicitError,
                "latest response with its Retry must expose a provider error");
        check(!read(text("Произошла ошибка сети",700),input("",null)).explicitError,
                "quoted/error-looking content without Retry is not an actionable provider error");
    }
    private static void toolbarDescendants(){
        UiNode voice=button("",1218),voiceLabel=text("",1218);
        voiceLabel.desc="Начать голосовой разговор";voiceLabel.ancestor=voice;
        UiNode attach=button("",1230),attachLabel=text("",1230);
        attachLabel.desc="Вложение";attachLabel.ancestor=attach;
        ProviderSignals result=read(text("Ответ: 3300 Н",900),button("Скопировать",1018),
                voice,voiceLabel,attach,attachLabel,input("",null));
        check(result.completedCopy,"voice and attachment labels below Copy must not hide completion");
        check(result.digest.equals("ответ: 3300 н\\n"),"toolbar descendants must not enter answer content");
        check(!read(voice,voiceLabel,attach,attachLabel,input("",null)).completedCopy,
                "toolbar controls alone cannot supply an answer");
    }
    private static void historicalError(){
        check(!read(text("Произошла ошибка сети",200),button("Повторить",320),
                text("Новый ответ: x = 3",800),button("Копировать",950),input("",null)).explicitError,
                "historical error must not poison a later valid answer");
        check(!read(text("Произошла ошибка сети",200),button("Повторить",320),
                text("Произошла ошибка измерения: объясним формулу",800),button("Копировать",950),input("",null)).explicitError,
                "old Retry cannot turn a later answer quoting an error into provider failure");
    }
    private static void errorDuringThinking(){
        check(!read(text("Произошла ошибка сети",200),button("Повторить",320),
                text("Думаю",800),button("Остановить",2280),input("",null)).explicitError,
                "old error plus active Stop/Thinking must keep waiting");
    }
    private static void lifecycle() throws Exception {
        Runner a=new Runner();
        check(!EngineLifecycle.hasFailed(a),"pending run may still use normal recovery");
        check(!EngineLifecycle.allowFinish(a,false),"pending run cannot navigate");
        EngineLifecycle.delivered(a);check(EngineLifecycle.allowFinish(a,false),"confirmed delivery permits finish");
        check(!EngineLifecycle.hasFailed(a),"delivery itself does not disable normal recovery");
        EngineLifecycle.failed(a);check(!EngineLifecycle.allowFinish(a,false),"later failure revokes navigation");
        check(EngineLifecycle.hasFailed(a),"terminal failure must block recovery relaunch");
        EngineLifecycle.delivered(a);check(!EngineLifecycle.allowNavigation(a),"late success cannot erase failure");
        Runner b=new Runner();EngineLifecycle.delivered(b);
        check(EngineLifecycle.allowNavigation(b),"different runners have isolated outcomes");
        check(!EngineLifecycle.allowFinish(b,true),"cancelled finish cannot navigate");
        check(EngineLifecycle.hasFailed(b),"cancelled outcome must block recovery relaunch");
        EngineLifecycle.delivered(b);EngineLifecycle.failed(b);
        check(!EngineLifecycle.allowNavigation(b),"late callbacks cannot erase cancellation");
        Runner c=new Runner();
        check(EngineLifecycle.suppressErrorReport(c,new Exception("failure")),"Even error report must be suppressed");
        EngineLifecycle.delivered(c);check(!EngineLifecycle.allowFinish(c,false),"reported failure preserves current chat");
        Runner d=new Runner();EngineLifecycle.checkNewChat(d,PKG,new UiSnapshot(text("current chat",700)));
        EngineLifecycle.delivered(d);check(EngineLifecycle.allowNavigation(d),"idle chat does not mark failure");
        UiNode foreign=button("Остановить",2280);foreign.pkg="com.other.app";
        EngineLifecycle.checkNewChat(d,PKG,new UiSnapshot(foreign));
        check(EngineLifecycle.allowNavigation(d),"launch transition's old window must leave locator waiting");
        Runner e=new Runner();boolean blocked=false;
        try{EngineLifecycle.checkNewChat(e,PKG,new UiSnapshot(text("Думаю",700)));}
        catch(Runner.StepFailed expected){blocked=true;}
        check(blocked,"visible Thinking blocks new chat even without Stop");
        EngineLifecycle.delivered(e);check(!EngineLifecycle.allowFinish(e,false),"blocked new chat cannot later go Home");
        Runner f=new Runner();blocked=false;
        try{EngineLifecycle.checkNewChat(f,PKG,new UiSnapshot(button("Остановить",2280)));}
        catch(Runner.StepFailed expected){blocked=true;}
        check(blocked,"visible generation blocks new chat");
    }
    public static void main(String[] args) throws Exception {
        switch(args[0]){
            case "controls":controlSignals();break;
            case "survey":case "survey-conversation":case "survey-quote":case "survey-newer-content":survey(args[0]);break;
            case "toolbar-descendants":toolbarDescendants();break;
            case "current-error":currentError();break;
            case "claude-footer":case "claude-newer":claudeFooter(args[0]);break;
            case "historical-error":historicalError();break;
            case "busy-error":errorDuringThinking();break;
            case "lifecycle":lifecycle();break;
            default:throw new AssertionError("unknown probe");
        }
        System.out.println(checks+" checks passed");
    }
}''',
}


class ProviderSignalsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bundled = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.javac = str(bundled / 'javac.exe') if (bundled / 'javac.exe').exists() else shutil.which('javac')
        cls.java = str(bundled / 'java.exe') if (bundled / 'java.exe').exists() else shutil.which('java')
        if not cls.javac or not cls.java:
            raise unittest.SkipTest('JDK required for production observation tests')
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-observation-test-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        source_paths = []
        for name, value in FAKES.items():
            path = cls.root / PKG / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding='utf-8')
            source_paths.append(str(path))
        source_paths += [str(ROOT / 'src' / PKG / 'automation' / name)
                         for name in ('ProviderSignals.java', 'EngineLifecycle.java', 'ProviderPolicy.java', 'ClaudePopups.java')]
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root), *source_paths],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def probe(self, scenario):
        result = subprocess.run([self.java, '-cp', str(self.root), 'io.github.ewfefrs.g2snap.automation.ObservationProbe', scenario],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_controls_and_package_scope(self):
        self.probe('controls')

    def test_personality_feedback_card_below_answer_does_not_hide_completion(self): self.probe('survey')
    def test_conversation_feedback_card_below_answer_does_not_hide_completion(self): self.probe('survey-conversation')
    def test_question_without_its_own_feedback_controls_is_still_content(self): self.probe('survey-quote')
    def test_real_text_below_feedback_card_still_blocks_old_copy(self): self.probe('survey-newer-content')

    def test_nonclickable_labels_inside_toolbar_buttons_do_not_block_completion(self):
        self.probe('toolbar-descendants')

    def test_claude_footer_disclaimer_and_hint_do_not_hide_completion(self): self.probe('claude-footer')
    def test_claude_newer_text_below_copy_still_blocks(self): self.probe('claude-newer')

    def test_latest_error_requires_its_retry(self):
        self.probe('current-error')

    def test_historical_error_cannot_poison_new_answer(self):
        self.probe('historical-error')

    def test_historical_error_during_thinking_keeps_waiting(self):
        self.probe('busy-error')

    def test_lifecycle_outcomes_and_new_chat_guard(self):
        self.probe('lifecycle')


if __name__ == '__main__':
    unittest.main()
