eSpace => {
 var targets = new[] { @@TARGETS@@ };
 var o = new List<string>();
 Func<OutSystems.Model.Types.ITypeSignature, string> ty = x => x == null ? "?" : x.ToString().Split('(')[0].Trim();
 Func<OutSystems.Model.Expressions.IExpression, string> ex = x => x == null ? "" : x.Text;
 Func<IEnumerable<OutSystems.Model.IArgument>, string> ar = xs => string.Join(";", xs.Select(a => (a == null || a.Parameter == null ? "?" : a.Parameter.Name) + "=" + (a == null ? "null" : ex(a.Value))));
 Func<IEnumerable<OutSystems.Model.IExtendedPropertySignature>, string> xp = xs => xs == null ? "" : string.Join(";", xs.Select(e => e.Property + "=" + ex(e.Value)));
 Func<OutSystems.Model.IObjectSignature, string> dest = d => d == null ? "-" : d.ToString().Split('(')[0].Trim();
 var jobs = new List<(int, List<OutSystems.Model.Logic.Nodes.IActionNode>)>();
 foreach (var tspec in targets) {
  IWebBlock blk = null; string flowName = "";
  foreach (var fl in eSpace.WebFlows) { var hit = fl.Nodes.OfType<IWebBlock>().FirstOrDefault(b => b.Name == tspec); if (hit != null) { blk = hit; flowName = fl.Name; break; } }
  if (blk == null) { o.Add("### " + tspec + " NOT FOUND"); continue; }
  o.Add("### " + blk.Name);
  o.Add("flow=" + flowName + " public=" + blk.Public);
  foreach (var x in blk.InputParameters) { o.Add("IN " + x.Name + ":" + ty(x.DataType) + (x.IsMandatory ? "" : " (optional)") + " default=" + ex(x.DefaultValue)); }
  foreach (var x in blk.LocalVariables) { o.Add("VAR " + x.Name + ":" + ty(x.DataType) + " default=" + ex(x.DefaultValue)); }
  o.Add("PREPARATION");
  if (blk.Preparation != null) { jobs.Add((o.Count, blk.Preparation.Nodes.ToList())); }
  foreach (var a in blk.ScreenActions) { o.Add("SCREEN_ACTION " + a.Name); jobs.Add((o.Count, a.Nodes.ToList())); }
  o.Add("WIDGETS");
  var wkey = new Dictionary<OutSystems.Model.UI.Web.Widgets.IWebWidget, string>();
  var wdep = new Dictionary<OutSystems.Model.UI.Web.Widgets.IWebWidget, int>();
  foreach (var z in blk.GetAllDescendantsOfType<OutSystems.Model.UI.Web.Widgets.IWebWidget>()) {
   var kz = ""; int dz = 0; OutSystems.Model.IObject ob = z;
   foreach (var lvl in new[] { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64 }) {
    var pr = ob.Parent; var po = pr as OutSystems.Model.IObject;
    kz = ob.IndexInParent.ToString("D4") + (kz == "" ? "" : "." + kz);
    if (po == null || pr is IWebBlock) { break; }
    if (pr is OutSystems.Model.UI.Web.Widgets.IWebWidget) { dz++; }
    ob = po;
   }
   wkey[z] = kz; wdep[z] = dz;
  }
  foreach (var w in wkey.Keys.OrderBy(z => wkey[z]).ToList()) {
   int d = wdep[w];
   var pad = "".PadLeft(2 + d * 2);
   var line = pad + w.GetType().Name;
   var bi = w as OutSystems.Model.UI.Web.Widgets.IWebBlockInstanceWidget;
   var pc = w as OutSystems.Model.UI.Web.Widgets.IPlaceholderContentWidget;
   var pw = w as OutSystems.Model.UI.Web.Widgets.IPlaceholderWidget;
   var iff = w as OutSystems.Model.UI.Web.Widgets.IIfWidget;
   var br = w as OutSystems.Model.UI.Web.Widgets.IIfBranchWidget;
   var txt = w as OutSystems.Model.UI.Web.Widgets.ITextWidget;
   var xe = w as OutSystems.Model.UI.Web.Widgets.IExpressionWidget;
   var ct = w as OutSystems.Model.UI.Web.Widgets.IContainerWidget;
   var lk = w as OutSystems.Model.UI.Web.Widgets.ILinkWidget;
   var bt = w as OutSystems.Model.UI.Web.Widgets.IButtonWidget;
   var lr = w as OutSystems.Model.UI.Web.Widgets.IListRecordsWidget;
   var tb = w as OutSystems.Model.UI.Web.Widgets.ITableRecordsWidget;
   var inp = w as OutSystems.Model.UI.Web.Widgets.IInputWidget;
   var cb = w as OutSystems.Model.UI.Web.Widgets.ICheckBoxWidget;
   var cmb = w as OutSystems.Model.UI.Web.Widgets.IComboBoxWidget;
   var rb = w as OutSystems.Model.UI.Web.Widgets.IRadioButtonWidget;
   var tw = w as OutSystems.Model.UI.Web.Widgets.ITableWidget;
   var rw = w as OutSystems.Model.UI.Web.Widgets.IRowWidget;
   var cl = w as OutSystems.Model.UI.Web.Widgets.ICellWidget;
   if (bi != null) {
    line += " " + bi.Name + " src=" + (bi.SourceBlock == null ? "<UNRESOLVED>" : bi.SourceBlock.Name) + " args=" + ar(bi.Arguments);
    var ev = string.Join(";", bi.EventHandlers.Select(h => (h.Event == null ? "?" : h.Event.Name) + "->" + dest(h.Handler)));
    if (bi.OnNotify != null && bi.OnNotify.Destination != null) { ev += (ev == "" ? "" : ";") + "Notify->" + dest(bi.OnNotify.Destination); }
    if (ev != "") line += " events=" + ev;
   }
   else if (pc != null) { line += " placeholder=" + (pc.Placeholder == null ? "?" : pc.Placeholder.Name); }
   else if (pw != null) { line += " " + pw.Name + " class=" + pw.StyleClasses + " ext=" + xp(pw.ExtendedProperties); }
   else if (iff != null) { line += " " + iff.Name + " cond=" + ex(iff.Condition); }
   else if (br != null) { var ip = br.Parent as OutSystems.Model.UI.Web.Widgets.IIfWidget; line += " " + (ip != null && ip.TrueBranch == br ? "TRUE" : "FALSE"); }
   else if (txt != null) { line += " text=\"" + txt.Text + "\" class=" + txt.StyleClasses + " ext=" + xp(txt.ExtendedProperties); }
   else if (xe != null) { line += " " + xe.Name + " value=" + ex(xe.Value) + " class=" + xe.StyleClasses + " escape=" + xe.EscapeContent + " ext=" + xp(xe.ExtendedProperties); }
   else if (ct != null) { line += " " + ct.Name + " display=" + ex(ct.Display) + " class=" + ct.StyleClasses + " width=" + ct.Width + " height=" + ct.Height + " align=" + ct.Align + " margin=" + ct.MarginLeft + "/" + ct.MarginTop + (ct.OnClick == null || ct.OnClick.Destination == null ? "" : " onclick=" + dest(ct.OnClick.Destination)) + " ext=" + xp(ct.ExtendedProperties); }
   else if (lk != null) { line += " " + lk.Name + " visible=" + ex(lk.Visible) + " enabled=" + ex(lk.Enabled) + " class=" + lk.StyleClasses + " onclick=" + dest(lk.OnClick.Destination) + " ext=" + xp(lk.ExtendedProperties); }
   else if (bt != null) { line += " " + bt.Name + " label=" + ex(bt.Label) + " visible=" + ex(bt.Visible) + " enabled=" + ex(bt.Enabled) + " class=" + bt.StyleClasses + " width=" + bt.Width + " onclick=" + dest(bt.OnClick.Destination) + " ext=" + xp(bt.ExtendedProperties); }
   else if (lr != null) { line += " " + lr.Name + " source=" + ex(lr.SourceRecordList) + " lines=" + ex(lr.LineCount) + " start=" + ex(lr.StartIndex) + " empty=" + ex(lr.EmptyMessage) + " class=" + lr.StyleClasses + " ext=" + xp(lr.ExtendedProperties); }
   else if (tb != null) { line += " " + tb.Name + " source=" + ex(tb.SourceRecordList) + " lines=" + ex(tb.LineCount) + " start=" + ex(tb.StartIndex) + " empty=" + ex(tb.EmptyMessage) + " header=" + tb.ShowHeader + " class=" + tb.StyleClasses + " width=" + tb.Width + " even=" + tb.EvenLineStyle + " odd=" + tb.OddLineStyle + " ext=" + xp(tb.ExtendedProperties); }
   else if (inp != null) { line += " " + inp.Name + " var=" + ex(inp.Variable) + " visible=" + ex(inp.Visible) + " enabled=" + ex(inp.Enabled) + " class=" + inp.StyleClasses + " width=" + inp.Width + " onchange=" + dest(inp.OnChange.Destination) + " ext=" + xp(inp.ExtendedProperties); }
   else if (cb != null) { line += " " + cb.Name + " var=" + ex(cb.Variable) + " onchange=" + dest(cb.OnChange.Destination); }
   else if (cmb != null) { line += " var=" + ex(cmb.Variable); }
   else if (rb != null) { line += " class=" + rb.StyleClasses + " " + rb.Name + " var=" + ex(rb.Variable) + " value=" + ex(rb.Value) + " onchange=" + dest(rb.OnChange.Destination); }
   else if (tw != null) { line += " " + tw.Name; }
   else if (cl != null) { line += " " + cl.Name; }
   o.Add(line);
  }
 }
 // @@NODES-PRINTER@@: the node lines of every action, inserted where it was listed (latest first, so earlier positions hold)
 foreach (var jb in jobs.AsEnumerable().Reverse().ToList()) {
  var r = new List<string>();
  var nodes = jb.Item2;
  var id = new Dictionary<OutSystems.Model.Logic.Nodes.IActionNode, int>();
  foreach (var nd0 in nodes) { id[nd0] = id.Count; }
  Func<OutSystems.Model.Logic.Nodes.IActionNode, string> tg = t => t == null ? "-" : (id.ContainsKey(t) ? id[t].ToString() : "?");
  foreach (var n in nodes) {
   var i = id[n];
   var an = n as OutSystems.Model.Logic.Nodes.IAssignNode;
   var inn = n as OutSystems.Model.Logic.Nodes.IIfNode;
   var sw = n as OutSystems.Model.Logic.Nodes.ISwitchNode;
   var fe = n as OutSystems.Model.Logic.Nodes.IForEachNode;
   var ag = n as OutSystems.Model.Logic.Nodes.IAggregateNode;
   var sq = n as OutSystems.Model.Logic.Nodes.ISQLNode;
   var es = n as OutSystems.Model.Logic.Nodes.IExecuteServerActionNode;
   var re = n as OutSystems.Model.Logic.Nodes.IRaiseExceptionNode;
   var js = n as OutSystems.Model.Logic.Nodes.IJavaScriptNode;
   var cm = n as OutSystems.Model.Logic.Nodes.ICommentNode;
   var eh = n as OutSystems.Model.Logic.Nodes.IExceptionHandlerNode;
   var st = n as OutSystems.Model.Logic.Nodes.IStartNode;
   var dn = n as OutSystems.Model.Logic.Nodes.IDestinationNode;
   var rf = n as OutSystems.Model.Logic.Nodes.IRefreshDataNode;
   var aj = n as OutSystems.Model.Logic.Nodes.IAjaxRefreshNode;
   var line = "  N" + i + " ";
   if (an != null) { line += "ASSIGN[" + an.Label + "] " + string.Join("; ", an.Assignments.Select(a => ex(a.Variable) + " = " + ex(a.Value))) + " ->" + tg(an.Target); }
   else if (inn != null) { line += "IF[" + inn.Label + "] " + ex(inn.Condition) + " T->" + tg(inn.TrueTarget) + " F->" + tg(inn.FalseTarget); }
   else if (sw != null) { line += "SWITCH " + string.Join("; ", sw.Conditions.Select(c => ex(c.Value) + " ->" + tg(c.Target))) + " other->" + tg(sw.OtherwiseTarget); }
   else if (fe != null) { line += "FOREACH " + ex(fe.RecordList) + " ->" + tg(fe.Target) + " cycle->" + tg(fe.CycleTarget); }
   else if (ag != null) {
    line += "AGGREGATE " + ag.Name + " max=" + ex(ag.MaxRecords);
    var dbg = ag.AsDatabaseAggregate;
    if (dbg != null) { line += " src=" + string.Join(",", dbg.Sources.Select(x => x.Name)) + " filters=" + string.Join(" && ", dbg.Filters.Select(f => ex(f.Condition))) + " joins=" + string.Join(" && ", dbg.Joins.Select(j => ex(j.Condition))) + " sorts=" + string.Join(",", dbg.Sorts.Select(x => ex(x.Attribute))) + " calc=" + string.Join(",", dbg.CalculatedAttributes.Select(x => x.Name + "=" + ex(x.Value))) + " groups=" + string.Join(",", dbg.GroupByAttributes.Select(x => x.Name + "=" + ex(x.Attribute))) + " aggs=" + string.Join(",", dbg.AggregatedAttributes.Select(x => x.Name + "=" + x.AggregationType + "(" + ex(x.Attribute) + ")")) + " groupFilters=" + string.Join(" && ", dbg.FiltersInGroupBy.Select(f => ex(f.Condition))) + " groupCalc=" + string.Join(",", dbg.CalculatedAttributesInGroupBy.Select(x => x.Name + "=" + ex(x.Value))) + " groupSorts=" + string.Join(",", dbg.SortsInGroupBy.Select(x => ex(x.Attribute))); }
    line += " ->" + tg(ag.Target);
   }
   else if (sq != null) { line += "SQL " + sq.Name + " args=" + ar(sq.Arguments) + " STMT=" + (sq.Statement == null ? "" : sq.Statement.Replace("\n", " ")) + " ->" + tg(sq.Target); }
   else if (es != null) { line += "CALL_SERVER " + es.Name + " action=" + (es.Action == null ? "null" : es.Action.Name) + " args=" + ar(es.Arguments) + " ->" + tg(es.Target); }
   else if (rf != null) { line += "REFRESH_DATA " + dest(rf.DataSource) + " args=" + ar(rf.Arguments) + " ->" + tg(rf.Target); }
   else if (aj != null) { line += "AJAX_REFRESH " + dest(aj.WidgetOrWebBlock) + " ->" + tg(aj.Target); }
   else if (re != null) { line += "RAISE " + (re.Exception == null ? "null" : re.Exception.ToString().Split((char)40)[0].Trim()) + " msg=" + ex(re.ExceptionMessage); }
   else if (js != null) { line += "JAVASCRIPT " + js.Name + " :: " + js.JavaScript + " ->" + tg(js.Target); }
   else if (cm != null) { line += "COMMENT " + cm.Text; }
   else if (eh != null) { line += "EXCEPTION_HANDLER " + (eh.Exception == null ? "all" : eh.Exception.ToString().Split((char)40)[0].Trim()) + " ->" + tg(eh.Target); }
   else if (dn != null) { line += "DESTINATION " + (dn.Destination == null ? "null" : dn.Destination.ToString().Split((char)40)[0].Trim()) + " args=" + ar(dn.Arguments); }
   else if (st != null) { line += "Start ->" + tg(st.Target); }
   else { line += n.GetType().Name; }
   r.Add(line);
  }
  o.InsertRange(jb.Item1, r);
 }
 throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join("\n", o));
}
