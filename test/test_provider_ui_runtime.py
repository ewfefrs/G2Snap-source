"""Exercise production attachment recognition with native-dump geometry and node ancestry."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_provider_signals import FAKES as OBSERVATION, ROOT, PKG


FAKES = {k:v for k,v in OBSERVATION.items() if k.startswith('core/')}
FAKES['core/Bounds.java'] = '''package io.github.ewfefrs.g2snap.core;
public class Bounds {int l,t,r,b;public Bounds(int a,int c,int d,int e){l=a;t=c;r=d;b=e;}
 public int getLeft(){return l;}public int getRight(){return r;}public int getTop(){return t;}public int getBottom(){return b;}
 public int getCenterX(){return (l+r)/2;}public int getCenterY(){return (t+b)/2;}}
'''
FAKES['core/UiNode.java'] = '''package io.github.ewfefrs.g2snap.core;
public class UiNode {
 public String text,desc,hint,pkg="com.openai.chatgpt",cls="android.view.View";
 public boolean visible=true,clickable,editable;public UiNode parent;public Bounds bounds;
 public UiNode(String label,String c,int l,int t,int r,int b){desc=label;cls=c;bounds=new Bounds(l,t,r,b);}
 public Bounds getBounds(){return bounds;}public String getText(){return text;}public String getDesc(){return desc;}
 public String getHint(){return hint;}public String getPackageName(){return pkg;}public String getClassName(){return cls;}
 public boolean getVisible(){return visible;}public boolean getEditable(){return editable;}public boolean getClickable(){return clickable;}
 public boolean getEnabled(){return true;}public boolean getScrollable(){return false;}public UiNode getParent(){return parent;}
 public UiNode clickTarget(int max){if(clickable)return this;UiNode p=parent;for(int i=0;p!=null&&i<max;i++,p=p.parent)if(p.clickable)return p;return this;}
}'''
FAKES['core/Finder.java'] = '''package io.github.ewfefrs.g2snap.core;
public class Finder {public static final Finder INSTANCE=new Finder();public int named;public boolean uploading,failed;
 public UiNode button(UiSnapshot s,String p,java.util.Collection names,int n){for(UiNode node:s.getNodes())if(p.equals(node.pkg)&&node.clickable)return node;return null;}
 public Attachments attachmentsLegacy(UiSnapshot s,String p,UiNode input,java.util.Collection names){return new Attachments(0,uploading,failed,named);}
 public static class Attachments {int thumbs,named;boolean uploading,failed;
 public Attachments(int t,boolean u,boolean f,int n){thumbs=t;uploading=u;failed=f;named=n;}
 public int getThumbs(){return thumbs;}public int getNamed(){return named;}public boolean getUploading(){return uploading;}public boolean getFailed(){return failed;}}
}'''
FAKES['core/UiLabels.java'] = '''package io.github.ewfefrs.g2snap.core;
public class UiLabels {public static final UiLabels INSTANCE=new UiLabels();
 public java.util.List getSEND(){return java.util.Collections.emptyList();}public java.util.List getATTACH(){return getSEND();}public java.util.List getNEW_CHAT(){return getSEND();}}
'''
FAKES['automation/AttachmentProbe.java'] = '''package io.github.ewfefrs.g2snap.automation;
import java.util.*;import io.github.ewfefrs.g2snap.core.*;
public class AttachmentProbe {
 static List<UiNode> nodes=new ArrayList<>();static UiNode input=node("","android.widget.EditText",84,1362,996,2142);
 static UiNode node(String label,String cls,int l,int t,int r,int b){UiNode n=new UiNode(label,cls,l,t,r,b);nodes.add(n);return n;}
 static UiNode card(int left,int right){return node("","android.view.View",left,954,right,1314);}
 static UiNode image(UiNode card,int l,int t,int r,int b){UiNode n=node("Вложение","android.widget.ImageView",l,t,r,b);n.clickable=true;n.parent=card;return n;}
 static UiNode remove(UiNode card,int left,int right){
  UiNode top=node("","android.view.View",left,954,right,1050);top.parent=card;
  UiNode target=node("","android.view.View",left-24,930,right+24,1074);target.parent=top;target.clickable=true;
  UiNode label=node("Удалить","android.view.View",left+12,966,right-12,1038);label.parent=target;return label;}
 static int count(){input.editable=true;return ProviderUi.attachments(Finder.INSTANCE,new UiSnapshot(nodes.toArray(new UiNode[0])),"com.openai.chatgpt",input,Collections.emptyList()).getThumbs();}
 static void expect(int want){int got=count();if(got!=want)throw new AssertionError("expected "+want+" composer attachments, got "+got);}
 public static void main(String[] args){String mode=args[0];
  if(mode.equals("covered-controls")||mode.equals("missing-window-controls")){
   UiNode send=node("Send","android.widget.Button",800,2000,1000,2100);send.clickable=true;
   UiSnapshot s=new UiSnapshot(input,send);s.topPkg=mode.equals("covered-controls")?"com.other":null;
   if(ProviderUi.send(Finder.INSTANCE,s,"com.openai.chatgpt",input)!=null
    ||ProviderUi.attach(Finder.INSTANCE,s,"com.openai.chatgpt",input)!=null
    ||ProviderUi.newChat(Finder.INSTANCE,s,"com.openai.chatgpt")!=null)
    throw new AssertionError("background or unknown window authorized control");
  }else if(mode.equals("four-clipped")){
   UiNode first=card(36,84);image(first,0,1074,84,1314);remove(first,36,84);
   for(int x:new int[]{108,420,732}){UiNode c=card(x,x+288);image(c,x,954,x+288,1314);remove(c,x+192,x+288);}expect(4);
  }else if(mode.equals("unrelated-delete")){
   UiNode first=card(36,84);image(first,0,1074,84,1314);remove(card(36,84),36,84);expect(0);
  }else if(mode.equals("tiny-icon")){
   UiNode c=card(36,84);image(c,0,1000,48,1048);remove(c,36,84);expect(0);
  }else if(mode.equals("old-image")){
   UiNode c=node("","android.view.View",36,200,324,560);image(c,36,200,324,560);remove(c,228,324);expect(0);
  }else if(mode.equals("hidden-or-foreign")){
   UiNode c=card(108,396),a=image(c,108,954,396,1314);a.visible=false;remove(c,300,396);
   UiNode d=card(420,708),b=image(d,420,954,708,1314);b.pkg="com.other";remove(d,612,708);expect(0);
  }else if(mode.equals("nested-duplicate")){
   UiNode c=card(108,396),outer=image(c,108,954,396,1314),inner=image(outer,120,966,384,1302);remove(c,300,396);expect(1);
  }else if(mode.equals("shifted-wrappers")){
   UiNode c=card(108,408),outer=image(c,108,954,396,1314);image(outer,120,966,408,1326);remove(c,300,396);expect(1);
  }else if(mode.equals("overlapping-distinct-cards")){
   UiNode a=card(108,396),b=card(300,588);image(a,108,954,396,1314);remove(a,300,396);
   image(b,300,954,588,1314);remove(b,492,588);expect(2);
  }else if(mode.equals("overlapping-shared-parent")){
   UiNode c=card(108,588);image(c,108,954,396,1314);image(c,300,954,588,1314);
   remove(c,300,396);remove(c,492,588);expect(2);
  }else if(mode.equals("complete-batch")){
   for(int x:new int[]{108,420,732}){UiNode c=card(x,x+288);image(c,x,954,x+288,1314);remove(c,x+192,x+288);}expect(3);
  }else if(mode.startsWith("claude-")){
   // Geometry and ancestry from the Claude 1.261021.51 composer dump (Samsung, 05.11.2026).
   String C="com.anthropic.claude";input=node("","android.widget.EditText",87,2019,993,2163);input.pkg=C;
   UiNode row=node("","android.view.View",48,1719,1032,2007);row.pkg=C;
   boolean photo=!mode.equals("claude-text-only"),loading=mode.equals("claude-uploading");
   if(photo){UiNode card=node("","android.view.View",72,1719,360,2007);card.pkg=C;card.clickable=true;card.parent=row;
    UiNode img=node(loading?"Предпросмотр прикрепленного изображения":"g2snap_1793881827206_1.jpg","android.view.View",72,1719,360,2007);img.pkg=C;img.parent=card;
    if(loading){UiNode bar=node("","android.widget.ProgressBar",168,1815,264,1911);bar.pkg=C;bar.parent=card;}
    UiNode t=node("","android.view.View",234,1701,378,1845);t.pkg=C;t.clickable=true;t.parent=row;
    UiNode del=node("Удалить","android.view.View",270,1737,342,1809);del.pkg=C;del.parent=t;}
   UiNode txt=node("","android.view.View",396,1719,684,2007);txt.pkg=C;txt.clickable=true;txt.parent=row;
   UiNode badge=node("","android.widget.TextView",438,1749,499,1799);badge.text="TXT";badge.desc=null;badge.pkg=C;badge.parent=txt;
   UiNode pasted=node("","android.widget.TextView",420,1873,660,1983);pasted.text="Вставленное содержимое";pasted.desc=null;pasted.pkg=C;pasted.parent=txt;
   UiNode t2=node("","android.view.View",558,1701,702,1845);t2.pkg=C;t2.clickable=true;t2.parent=row;
   UiNode del2=node("Удалить","android.view.View",594,1737,666,1809);del2.pkg=C;del2.parent=t2;
   input.editable=true;
   Finder.Attachments a=ProviderUi.attachments(Finder.INSTANCE,new UiSnapshot(nodes.toArray(new UiNode[0])),C,input,Collections.emptyList());
   int want=mode.equals("claude-uploading")?1:0;
   if(a.getThumbs()!=want)throw new AssertionError("claude thumbs "+a.getThumbs()+" want "+want);
   if(a.getUploading()!=loading)throw new AssertionError("claude uploading "+a.getUploading());
  }else if(mode.equals("no-removal")){
   UiNode c=card(108,396);image(c,108,954,396,1314);expect(0);
  }else throw new AssertionError(mode);
 }
}'''


class ProviderUiRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='g2snap-attachment-runtime-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin=Path(cls.temp.name)
        jbr=Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java=str(jbr/'java.exe')
        files=[]
        for name,value in FAKES.items():
            path=cls.bin/PKG/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value,encoding='utf-8');files.append(str(path))
        for name in ('ProviderUi','ProviderSignals','ProviderPolicy','ClaudePopups','ClaudeScreen'):
            files.append(str(ROOT/'src'/PKG/'automation'/f'{name}.java'))
        r=subprocess.run([str(jbr/'javac.exe'),'--release','11','-encoding','UTF-8','-d',str(cls.bin),*files],capture_output=True,text=True,encoding='utf-8',errors='replace')
        if r.returncode:raise AssertionError(r.stdout+r.stderr)

    def probe(self,scenario):
        r=subprocess.run([self.java,'-Dfile.encoding=UTF-8','-cp',str(self.bin),'io.github.ewfefrs.g2snap.automation.AttachmentProbe',scenario],capture_output=True,text=True,encoding='utf-8',errors='replace')
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_four_previews_in_phone_dump_include_clipped_first_card(self):self.probe('four-clipped')
    def test_unrelated_delete_cannot_prove_a_clipped_image(self):self.probe('unrelated-delete')
    def test_tiny_edge_icon_is_not_an_attachment(self):self.probe('tiny-icon')
    def test_historical_image_is_not_a_current_attachment(self):self.probe('old-image')
    def test_hidden_and_foreign_images_do_not_count(self):self.probe('hidden-or-foreign')
    def test_nested_image_wrappers_count_once(self):self.probe('nested-duplicate')
    def test_shifted_overlapping_wrappers_with_one_remove_count_once(self):self.probe('shifted-wrappers')
    def test_overlapping_distinct_cards_keep_their_own_remove_controls(self):self.probe('overlapping-distinct-cards')
    def test_distinct_images_in_one_container_are_not_merged_by_overlap(self):self.probe('overlapping-shared-parent')
    def test_regular_complete_batch_still_counts_every_image(self):self.probe('complete-batch')
    def test_preview_without_remove_evidence_does_not_count(self):self.probe('no-removal')
    def test_claude_uploading_preview_counts_and_reports_upload(self):self.probe('claude-uploading')
    def test_claude_uploaded_named_photo_is_left_to_filename_match(self):self.probe('claude-uploaded')
    def test_claude_pasted_prompt_card_is_not_a_photo(self):self.probe('claude-text-only')
    def test_background_provider_controls_are_not_actionable(self):self.probe('covered-controls')
    def test_missing_foreground_window_does_not_authorize_controls(self):self.probe('missing-window-controls')


if __name__=='__main__':unittest.main()
