import json, os, re, shutil, subprocess, tempfile, unittest

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "template", "changelog.html")


class TemplateScriptTest(unittest.TestCase):
    """A syntax error in the page script leaves the whole page empty: check every <script> block with `node --check`."""

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_scripts_parse(self):
        html = open(TEMPLATE, encoding="utf-8").read()
        scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
        self.assertTrue(scripts)
        with tempfile.TemporaryDirectory() as d:
            for i, js in enumerate(scripts):
                f = os.path.join(d, f"script{i}.js")
                open(f, "w", encoding="utf-8").write(js)
                r = subprocess.run(["node", "--check", f], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_lineage_text(self):
        """The release header shows one short line; the details go to the tooltip."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const plural=[\s\S]*?\nfunction lineage\(r\)\{[\s\S]*?</div>`\}", html).group(0)
        js = src + """
const esc=s=>String(s),vlink=(v,l=v)=>l;
const fork={v:"4.4.0",frm:"4.3.12",to:"4.4.0",fk:{sha:"55d2c0721c",date:"2026-05-15",base:"4.3.3",after:356,ahead:76,behind:99,missing:["4.3.4 – 4.3.12"]}};
const anc={v:"4.3.12",frm:"4.3.11",to:"4.3.12",fk:{sha:"4e61d0b07e",date:"2026-09-17",base:"4.3.11",after:0,ahead:42,behind:0,missing:[]}};
const big={v:"4.2.3",frm:"4.2.2",to:"4.2.3",st:{new:88,dup:7717,excluded:8468},fk:{sha:"1aaaa39212",date:"2024-05-24",base:"4.2.2",after:0,ahead:16273,behind:0,missing:[]}};
const small={...big,st:{new:80,dup:10,excluded:10},fk:{...big.fk,ahead:100}};
console.log(JSON.stringify([lineage(fork),lineageTip(fork),lineage(anc),lineage({v:"x"}),lineage(big),lineage(small)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        line, tip, anc, none, big, small = json.loads(r.stdout)
        self.assertIn("Forked from the <b>4.3.x</b> line on 2026-05-15 (<code>55d2c07</code>), 356 commits after <b>4.3.3</b></div>", line)
        self.assertNotIn("Not included", line.split(">", 1)[1])  # visible text only; the tooltip has it
        self.assertEqual(tip.split("\n"), ["Fork point: git merge-base 4.3.12 4.4.0", "Last release in its history: 4.3.3 + 356 commits",
                                           "76 new commits", "Not included: 4.3.4 – 4.3.12, 99 commits of 4.3.12 (their fixes show here only if ported)"])
        self.assertIn("Started from <b>4.3.11</b></div>", anc)
        self.assertEqual(none, "")
        self.assertNotIn("after", anc)  # no fork: nothing to add
        self.assertIn("Only 88 of its 16,273 commits are new here: 7,717 are shown in other releases, 8,468 are excluded", big)
        self.assertNotIn("Only", small)  # most commits are new: no note
        self.assertNotIn("Only", line)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_line_start_box(self):
        """The bottom of a line's column says where the line starts, from its oldest release."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const forkedFrom=.*", html).group(0) + "\n" + re.search(r"function lineStart[\s\S]*?(?=\nconst CLOSED)", html).group(0)
        js = src + """
const esc=s=>String(s),vlink=(v,l=v)=>l,ms=d=>Date.parse(d+"T00:00:00Z"),lineageTip=r=>"tip "+r.frm;
const rs=[{v:"1.4.0",line:"1.4.x",date:"2026-09-01",un:true,frm:"1.3.2",fk:{sha:"11fe4c1aaa",date:"2026-05-01",behind:86}},
 {v:"1.3.1",line:"1.3.x",date:"2026-03-01",frm:"1.3.0",fk:{sha:"abc",date:"2026-02-20",behind:0}},
 {v:"1.3.0",line:"1.3.x",date:"2026-01-10",frm:"1.2.1",fk:{sha:"9f8e7d6c5b",date:"2026-01-02",behind:3}},
 {v:"qa",line:"qa",date:"2026-09-02",un:true,frm:"1.3.2"},{v:"x",line:"x",date:"2026-01-01"},
 {v:"uat",line:"uat",date:"2026-09-02",un:true,frm:"develop",fk:{sha:"abcdef1234",date:"2026-08-01",behind:2}}];
console.log(JSON.stringify(["1.4.x","1.3.x","qa","x","none","uat"].map(l=>lineStart(l,rs))));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        dev, sup, qa, no_frm, none, uat = json.loads(r.stdout)
        self.assertIn("line starts here", dev)
        self.assertIn("<b>1.4.x</b> forked at <code>11fe4c1</code> (2026-05-01) from the <b>1.3.x</b> line", dev)
        self.assertIn("from <b>develop</b></div>", uat)  # cut from a branch: its name
        self.assertIn("<b>1.3.x</b> forked at <code>9f8e7d6</code> (2026-01-02) from the <b>1.2.x</b> line", sup)  # oldest release of the line
        self.assertIn("<b>qa</b> started from <b>1.3.2</b></div>", qa)  # no lineage: no date
        self.assertEqual((no_frm, none), ("", ""))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_active_unreleased_card_on_top(self):
        """In the columns view an unreleased card of an active line heads its column at the newest date; a closed line's does not."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const TOP=.*\n for\(const l in lineCards\).*\n", html).group(0)
        js = """
const D={releases:[{v:"4.1.13",line:"4.1.x",date:"2026-10-05"},{v:"4.1.x (unreleased)",line:"4.1.x",date:"2026-11-23",un:true},
 {v:"4.2.x (unreleased)",line:"4.2.x",date:"2026-11-26",un:true},{v:"4.0.3",line:"4.0.x",date:"2023-07-12"},
 {v:"4.0.x (unreleased)",line:"4.0.x",date:"2023-09-06",un:true}]};
const CLOSED={"4.0.x":"closed"},lineCards={};
D.releases.forEach(r=>(lineCards[r.line]=lineCards[r.line]||[]).push({r}));
""" + src + """
console.log(JSON.stringify(Object.fromEntries(Object.values(lineCards).flat().map(c=>[c.r.v,[c.lo,c.hi]]))));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads(r.stdout)
        self.assertEqual(rows["4.1.x (unreleased)"], ["2026-10-05", "2026-11-26"])  # last commit 11-23, shown on top
        self.assertEqual(rows["4.2.x (unreleased)"][1], "2026-11-26")
        self.assertEqual(rows["4.0.x (unreleased)"][1], "2023-09-06")  # closed line: stays at its last commit
        self.assertEqual(rows["4.1.13"], ["0000", "2026-10-05"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_line_starts_after_its_fork(self):
        """In the columns view a line's oldest card starts at the line's start (fork point, else the tag it starts from):
        a change dated before it is placed the day after, never below the "line starts here" point."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const TOP=.*\n for\(const l in lineCards\).*\n", html).group(0) + re.search(r"const place=.*\n", html).group(0)
        js = """
const ms=d=>Date.parse(d+"T00:00:00Z");
const D={releases:[{v:"4.0.3",line:"4.0.x",date:"2023-07-12"},{v:"4.1.0",line:"4.1.x",date:"2023-10-11",frm:"4.0.3",fk:{date:"2023-07-12",behind:0}},
 {v:"4.1.1",line:"4.1.x",date:"2023-11-02",frm:"4.1.0",fk:{date:"2023-10-11",behind:0}},{v:"4.3.12",line:"4.3.x",date:"2026-11-03"},
 {v:"4.4.0",line:"4.4.x",date:"2026-07-31",frm:"4.3.12",fk:{date:"2026-05-15",behind:75}},{v:"1.3.0",line:"1.3.x",date:"2026-01-10",frm:"4.0.3"}]};
const CLOSED={},lineCards={};
D.releases.forEach(r=>(lineCards[r.line]=lineCards[r.line]||[]).push({r}));
""" + src + """
const lo=Object.fromEntries(Object.values(lineCards).flat().map(c=>[c.r.v,c.lo]));
console.log(JSON.stringify([lo,place("2023-07-04",lo["4.1.0"],"2023-10-11"),place("2023-08-01",lo["4.1.0"],"2023-10-11")]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        lo, early, inside = json.loads(r.stdout)
        self.assertEqual(lo["4.1.0"], "2023-07-12")  # started from 4.0.3: fork point = the 4.0.3 tag
        self.assertEqual(lo["4.1.1"], "2023-10-11")  # not the oldest card: starts at the card below it
        self.assertEqual(lo["4.4.0"], "2026-05-15")  # forked from an older point of 4.3.12's history: the fork date
        self.assertEqual(lo["1.3.0"], "2023-07-12")  # no lineage data: the date of the tag it starts from
        self.assertEqual(lo["4.0.3"], "0000")  # no start known: unbounded
        self.assertEqual((early, inside), ("2023-07-13", "2023-08-01"))  # written before 4.0.3, merged after: shown just after it

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_environment_line_heads_the_columns(self):
        """A line without a number (a test environment branch) comes first; numbered lines stay newest first."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const vnum=.*\n", html).group(0) + re.search(r"const lnum=.*\nconst LINES=.*\n", html).group(0)
        js = 'const D={releases:[{line:"1.2.x"},{line:"qa"},{line:"1.10.x"},{line:"1.9.x"}]};' + src + "console.log(JSON.stringify(LINES));"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["qa", "1.10.x", "1.9.x", "1.2.x"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_line_without_release_is_all_yellow(self):
        """LIN-12..14: a line with no release yet has one unreleased (yellow) connector from its fork point to its snapshot,
        with no second dashed line over it; a line with a release keeps its blue connector and its yellow end."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = (re.search(r"const X=d=>[\s\S]*?\nfunction lanes\(q\)\{[\s\S]*?(?=\n// a click on a version number)", html).group(0) + "\n"
               + re.search(r"const lineOf=[\s\S]*?(?=\n// timeline labels)", html).group(0))
        js = """
const esc=s=>String(s),ms=d=>Date.parse(d+"T00:00:00Z"),t0=ms("2026-01-01"),t1=ms("2026-12-31"),on={hf:true},sel={},byV={},declutter=()=>{};
const LINES=["qa","1.4.x","1.3.x","0.9.x"],r=(line,v,date,o)=>({line,v,date,tickets:[],snap:v,...o}),fk=date=>({sha:"11fe4c1aaa",date});
const D={releases:[r("1.3.x","1.3.0","2026-03-01",{frm:"1.2.0",fk:fk("2026-02-01")}),r("1.3.x","1.3.2","2026-06-01",{frm:"1.3.0",fk:fk("2026-03-01")}),
 r("1.3.x","1.3.3-SNAPSHOT","2026-10-01",{un:true,frm:"1.3.2",fk:fk("2026-06-01")}),
 r("1.4.x","1.4.0-SNAPSHOT","2026-10-01",{un:true,frm:"1.3.2",fk:fk("2026-02-15")}),
 r("qa","QA","2026-09-01",{un:true,frm:"1.3.2"}),r("0.9.x","0.9.1","2026-05-01",{frm:"1.3.0",fk:fk("2026-03-01")})]};
let svg="";const box={left:0,top:0,width:1000,height:58};
const el={innerHTML:"",getBoundingClientRect:()=>box,querySelector:()=>null,insertAdjacentHTML:(p,h)=>{svg=h},
 querySelectorAll:q=>q===".lane"?LINES.map(l=>({dataset:{l},querySelector:()=>({getBoundingClientRect:()=>box})})):[]};
const document={getElementById:()=>el};
""" + src + """
lanes("");
const lane=l=>el.innerHTML.split('<div class="lane"').find(x=>x.startsWith(` data-l="${l}"`));
console.log(JSON.stringify([LINES.map(l=>(lane(l).match(/class="seg u"/g)||[]).length),svg.match(/<g[^>]*><title>\\S+/g)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        segs, connectors = json.loads(r.stdout)
        # 1.4.x: its connector is the yellow line; qa: no lineage, so no connector and it keeps the segment; 1.3.x: its end
        self.assertEqual(segs, [1, 0, 1, 0])
        # 1.3.x has no connector here (its parent 1.2.x is not on the page); 0.9.x starts with a release: blue
        self.assertEqual(connectors, ['<g class="un"><title>1.4.0-SNAPSHOT', "<g><title>0.9.1"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_timeline_labels_fit(self):
        """Timeline labels stay inside the track; one that would overlap the label kept on its right is hidden."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"function fitLabels\(.*\n.*\n", html).group(0)
        js = src + """
console.log(JSON.stringify([fitLabels([{l:0,r:30},{l:20,r:50},{l:100,r:130},{l:180,r:230}],0,200),
                            fitLabels([{l:-10,r:20}],0,200)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        crowded, left = json.loads(r.stdout)
        self.assertEqual([(f["dx"], f["show"]) for f in crowded], [(0, False), (0, True), (0, True), (-30, True)])
        self.assertEqual((left[0]["dx"], left[0]["show"]), (10, True))  # pulled inside the left edge

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_timeline_newest_label_wins(self):
        """A wide snapshot label pulled left at the track's end hides the tag label before it, not the other way round
        (4.4.4-SNAPSHOT on the day 4.4.3 was tagged, with 4.4.2's label just left of the end)."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"function fitLabels\(.*\n.*\n", html).group(0)
        js = src + "console.log(JSON.stringify(fitLabels([{l:50,r:80},{l:160,r:190},{l:185,r:255}],0,200)));"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([(f["dx"], f["show"]) for f in json.loads(r.stdout)], [(0, True), (0, False), (-55, True)])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_snapshot_header_above_same_day_tag(self):
        """A support line tagged on the newest date: its snapshot card heads the column, the new tag comes right below."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const real=.*\n.*\n P\.sort\(.*\n", html).group(0)
        js = """const tag={v:"4.4.3",un:false},snap={v:"4.4.x (unreleased)",un:true},dev={v:"4.5.0 (unreleased)",un:true};
const P=[{k:"2026-12-07",ph:0,head:true,c:{r:tag}},{k:"2026-12-07",ph:1,d0:"2026-12-07",c:{r:tag}},
 {k:"2026-12-07",ph:0,head:true,c:{r:snap}},{k:"2026-12-07",ph:0,head:true,c:{r:dev}},{k:"2026-11-03",ph:0,head:true,c:{r:{v:"4.4.2"}}}];
""" + src + "console.log(JSON.stringify(P.map(p=>p.c.r.v+(p.head?'':' item'))));"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["4.4.x (unreleased)", "4.5.0 (unreleased)", "4.4.3", "4.4.3 item", "4.4.2"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_title_range_from_data(self):
        """The page title's version range comes from the releases: lowest tag -> newest tag or snapshot."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const vnum=.*\nconst cmp=.*\n", html).group(0) + re.search(r"const range=.*\n.*\n", html).group(0)
        js = src + """
console.log(JSON.stringify([range([{v:"4.3.4.23102025"},{v:"4.0.0"},{v:"4.0.x (unreleased)",un:true,snap:"Never released (line closed)"},
  {v:"4.5.x (unreleased)",un:true,snap:"4.5.0-SNAPSHOT"},{v:"4.4.2"}]),range([{v:"x",un:true,snap:"Never released"}])]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ["4.0.0 → 4.5.0", ""])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_tags_of_a_change(self):
        """A change shows the AI tags of its tickets, or of its commit when it has no ticket; a merged item shows them all once."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const tagsOf=.*\n", html).group(0)
        js = """const AI={"A-1":{tags:["backend","api"]},"A-2":{tags:["api","frontend"]},"commit:abc":{tags:["database"]}};
""" + src + """
console.log(JSON.stringify([tagsOf({ids:[{id:"A-1"}]}),tagsOf({ids:[],c:"abc"}),tagsOf({ids:[{id:"A-9"}]}),
  tagsOf({ids:[{id:"A-1"},{id:"A-2"}],merged:[{ids:[{id:"A-1"}]},{ids:[{id:"A-2"}]},{ids:[],c:"abc"}]})]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [["backend", "api"], ["database"], [], ["backend", "api", "frontend", "database"]])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_release_tags_line(self):
        """TAG-03: the hover card lists the release tags of a change as runs of consecutive tags of one line."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const TAGV=[\s\S]*?\nfunction tagsLine\(es\)\{[\s\S]*?</div>`\}", html).group(0)
        js = """const vlink=v=>v;const D={releases:[
 {v:"4.3.1",line:"4.3.x"},{v:"4.3.2",line:"4.3.x"},{v:"4.3.3",line:"4.3.x"},{v:"4.3.4",line:"4.3.x"},
 {v:"4.4.0",line:"4.4.x"},{v:"4.4.1",line:"4.4.x"},{v:"4.4.x (unreleased)",line:"4.4.x",un:true}]};
const relOf={};D.releases.forEach(r=>relOf[r.v]=r);
""" + src + """
console.log(JSON.stringify([tagsLine([{tg:["4.3.2","4.3.3"]},{tg:["4.3.4","4.4.0","4.4.1","4.3.2"]}]),
  tagsLine([{tg:["4.3.1","4.3.3"]}]),tagsLine([{tg:["4.4.1"]}]),tagsLine([{tg:[]}]),tagsLine([{}])]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [
            '<div class="tcm">In 5 release tags: 4.3.2 – 4.3.4, 4.4.0 – 4.4.1</div>',   # a run stops at the end of a line
            '<div class="tcm">In 2 release tags: 4.3.1, 4.3.3</div>',
            '<div class="tcm">In 1 release tag: 4.4.1</div>',
            '<div class="tcm">In no release tag yet</div>',
            ""])                                                                         # data of an older process

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_tag_colors(self):
        """Each configured tag gets its own hue, evenly spaced in config order; a tag not in the config keeps the plain chip."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = re.search(r"const TAGS=.*\nconst tagChip=.*\n", html).group(0)
        js = """const esc=s=>String(s);const D={meta:{tags:["backend","api","frontend","database"]}};
""" + src + """
console.log(JSON.stringify([TAGS.map(tagHue),tagHue("old"),tagChip("api"),tagChip("old")]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        hues, unknown, api, old = json.loads(r.stdout)
        self.assertEqual(hues, [0, 90, 180, 270])
        self.assertIsNone(unknown)
        self.assertIn('class="tg" style="--h:90"', api)
        self.assertIn('class="tg" title=', old)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_similar_titles_label(self):
        """A box of separate changes names the full words their titles share; each change stays its own item."""
        html = open(TEMPLATE, encoding="utf-8").read()
        src = (re.search(r"const STOP=[\s\S]*?\n return out\}", html).group(0) + "\n"
               + re.search(r"const whyTip=[\s\S]*?</span>`\}", html).group(0))
        js = "const esc=s=>String(s);" + src + """
const c=(ti,d="2026-11-03",o={})=>({ti,d,ids:[],...o});
const one=mergeSeq([c("Bump Design system to latest version"),c("consume the design system as @platform/csa-design-system")]);
const cut=mergeSeq([c("notification templates list"),c("remove notification templates")]);
const chain=mergeSeq([c("alpha beta gamma","2026-11-03"),c("beta gamma delta","2026-11-02"),c("gamma delta zeta","2026-11-01")]);
const many=mergeSeq([c("red green blue black white"),c("red green blue black white")]);
const apart=mergeSeq([c("design system one"),c("design system two","2026-11-02",{sh:"k"}),c("other words here","2026-11-01")]);
console.log(JSON.stringify([one.length,one[0].merged.map(m=>m.ti),whyTag(one[0]),[...cut[0].why.values()],
  [...chain[0].why.values()],whyTag(many[0]),apart.map(x=>!!x.merged)]));"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        n, titles, label, cut, chain, many, apart = json.loads(r.stdout)
        self.assertEqual((n, len(titles)), (1, 2))
        self.assertIn("Similar titles: <b>design system</b></span>", label)
        self.assertIn("Separate changes", label)
        self.assertEqual(cut, ["notification templates"])  # compared on 7 letters, shown in full
        self.assertEqual(chain, ["beta gamma", "gamma delta"])
        self.assertIn("+1</span>", many)
        self.assertIn("All shared words: red green, green blue, blue black, black white", many)
        self.assertEqual(apart, [False, False, False])

    def test_no_fixed_version_range(self):
        """The template carries no hard-coded version range in its title or heading."""
        html = open(TEMPLATE, encoding="utf-8").read()
        self.assertIsNone(re.search(r"<(title|h1)[^>]*>[^<]*\d+\.\d+\.\d+", html))


if __name__ == "__main__":
    unittest.main()
