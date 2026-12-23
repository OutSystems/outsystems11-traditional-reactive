eSpace => {
 var targets = new[] { @@TARGETS@@ };
 var o = new List<string>();
 Func<OutSystems.Model.Types.ITypeSignature, string> ty = x => x == null ? "?" : x.ToString().Split('(')[0].Trim();
 Func<OutSystems.Model.Expressions.IExpression, string> ex = x => x == null ? "" : x.Text;
 Func<IEnumerable<OutSystems.Model.IArgument>, string> ar = xs => string.Join(";", xs.Select(a => (a == null || a.Parameter == null ? "?" : a.Parameter.Name) + "=" + (a == null ? "null" : ex(a.Value))));
 Func<IEnumerable<OutSystems.Model.IExtendedPropertySignature>, string> xp = xs => xs == null ? "" : string.Join(";", xs.Select(e => e.Property + "=" + ex(e.Value)));
 Func<OutSystems.Model.IObjectSignature, string> dest = d => d == null ? "-" : d.ToString().Split('(')[0].Trim();
 Func<IEnumerable<OutSystems.Model.UI.Mobile.Events.IEvent>, string> evs = xs => (xs == null || !xs.Any(e => e != null && e.Handler != null)) ? "" : " events=" + string.Join(";", xs.Where(e => e != null && e.Handler != null).Select(e => e.Event + "->" + e.Handler.ToString().Split('(')[0].Trim() + (e.Arguments.Any() ? "(" + ar(e.Arguments) + ")" : "")));
 var jobs = new List<(int, List<OutSystems.Model.Logic.Nodes.IActionNode>)>();
 foreach (var tspec in targets) {
  IMobileBlock blk = null; string flowName = "";
  foreach (var fl in eSpace.MobileFlows) { var hit = fl.Nodes.OfType<IMobileBlock>().FirstOrDefault(b => b.Name == tspec); if (hit != null) { blk = hit; flowName = fl.Name; break; } }
  if (blk == null) { o.Add("### " + tspec + " NOT FOUND"); continue; }
  o.Add("### " + blk.Name);
  o.Add("flow=" + flowName + " public=" + blk.Public);
  foreach (var x in blk.InputParameters) { o.Add("IN " + x.Name + ":" + ty(x.DataType) + (x.IsMandatory ? "" : " (optional)") + " default=" + ex(x.DefaultValue)); }
  foreach (var x in blk.Events) { o.Add("EVENT " + x.Name); }
  foreach (var x in blk.LocalVariables) { o.Add("VAR " + x.Name + ":" + ty(x.DataType) + " default=" + ex(x.DefaultValue)); }
  o.Add("LIFECYCLE init=" + dest(blk.OnInitialize.Destination) + " params=" + dest(blk.OnParametersChanged.Destination) + " ready=" + dest(blk.OnReady.Destination) + " render=" + dest(blk.OnRender.Destination) + " destroy=" + dest(blk.OnDestroy.Destination));
  foreach (var a in blk.ScreenActions) { o.Add("SCREEN_ACTION " + a.Name); jobs.Add((o.Count, a.Nodes.ToList())); }
  foreach (var a in blk.DataActions) {
   o.Add("DATA_ACTION " + a.Name + " fetch=" + a.Fetch + " out=" + string.Join(",", a.OutputParameters.Select(z => z.Name + ":" + ty(z.DataType))));
   jobs.Add((o.Count, a.Nodes.ToList()));
  }
  foreach (var a in blk.ScreenAggregates) { o.Add("SCREEN_AGGREGATE " + a.Name + " fetch=" + a.Fetch); }
  o.Add("WIDGETS");
  var wkey = new Dictionary<OutSystems.Model.UI.Mobile.Widgets.IMobileWidget, string>();
  var wdep = new Dictionary<OutSystems.Model.UI.Mobile.Widgets.IMobileWidget, int>();
  foreach (var z in blk.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.Widgets.IMobileWidget>()) {
   var kz = ""; int dz = 0; OutSystems.Model.IObject ob = z;
   foreach (var lvl in new[] { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64 }) {
    var pr = ob.Parent; var po = pr as OutSystems.Model.IObject;
    kz = ob.IndexInParent.ToString("D4") + (kz == "" ? "" : "." + kz);
    if (po == null || pr is IMobileBlock) { break; }
    if (pr is OutSystems.Model.UI.Mobile.Widgets.IMobileWidget) { dz++; }
    ob = po;
   }
   wkey[z] = kz; wdep[z] = dz;
  }
  foreach (var w in wkey.Keys.OrderBy(z => wkey[z]).ToList()) {
   int d = wdep[w];
   var pad = "".PadLeft(2 + d * 2);
   var line = pad + w.GetType().Name;
   var bi = w as OutSystems.Model.UI.Mobile.Widgets.IMobileBlockInstanceWidget;
   var cn = w as OutSystems.Model.UI.Mobile.Widgets.IContent;
   var pc = w as OutSystems.Model.UI.Mobile.Widgets.IPlaceholderContentWidget;
   var pw = w as OutSystems.Model.UI.Mobile.Widgets.IPlaceholderWidget;
   var iff = w as OutSystems.Model.UI.Mobile.Widgets.IIfWidget;
   var txt = w as OutSystems.Model.UI.Mobile.Widgets.ITextWidget;
   var br = w as OutSystems.Model.UI.Mobile.Widgets.IIfBranchWidget;
   var ct = w as ServiceStudio.Plugin.NRWidgets.IContainer;
   var fm = w as ServiceStudio.Plugin.NRWidgets.IForm;
   var xe = w as ServiceStudio.Plugin.NRWidgets.IExpression;
   var lk = w as ServiceStudio.Plugin.NRWidgets.ILink;
   var bt = w as ServiceStudio.Plugin.NRWidgets.IButton;
   var ls = w as ServiceStudio.Plugin.NRWidgets.IList;
   var tb = w as ServiceStudio.Plugin.NRWidgets.ITableRecords;
   var hc = w as ServiceStudio.Plugin.NRWidgets.IHeaderCell;
   var inp = w as ServiceStudio.Plugin.NRWidgets.IInput;
   var dd = w as ServiceStudio.Plugin.NRWidgets.IDropdown;
   var rg = w as ServiceStudio.Plugin.NRWidgets.IRadioGroup;
   var rb = w as ServiceStudio.Plugin.NRWidgets.IRadioButton;
   var im = w as ServiceStudio.Plugin.NRWidgets.IImage;
   var ic = w as ServiceStudio.Plugin.NRWidgets.IIcon;
   var cb = w as ServiceStudio.Plugin.NRWidgets.ICheckbox;
   var sc = w as ServiceStudio.Plugin.NRWidgets.ISwitch;
   if (bi != null) {
    line += " " + bi.Name + " src=" + (bi.SourceBlock == null ? "<UNRESOLVED>" : bi.SourceBlock.Name) + " args=" + ar(bi.Arguments);
    var ev = string.Join(";", bi.EventHandlers.Select(h => (h.Event == null ? "?" : h.Event.Name) + "->" + dest(h.Handler)));
    if (ev != "") line += " events=" + ev;
   }
   else if (cn != null) { line += " content=" + cn.Name; }
   else if (pc != null) { line += " placeholder=" + (pc.Placeholder == null ? "?" : pc.Placeholder.Name); }
   else if (pw != null) { line += " " + pw.Name + " class=" + ex(pw.StyleClasses) + " margin=" + pw.MarginLeft + "/" + pw.MarginTop + " ext=" + xp(pw.ExtendedProperties); }
   else if (iff != null) { line += " " + iff.Name + " cond=" + ex(iff.Condition); }
   else if (br != null) { var ip = br.Parent as OutSystems.Model.UI.Mobile.Widgets.IIfWidget; line += " " + (ip != null && ip.TrueBranch == br ? "TRUE" : "FALSE"); }
   else if (txt != null) { line += " text=\"" + txt.Text + "\" class=" + ex(txt.StyleClasses) + " ext=" + xp(txt.ExtendedProperties); }
   else if (xe != null) { line += " " + xe.Name + " value=" + ex(xe.Value) + " style=" + ex(xe.Style) + evs(xe.Events) + " ext=" + xp(xe.ExtendedProperties); }
   else if (fm != null) { line += " " + fm.Name + " style=" + ex(fm.Style); }
   else if (ct != null) { line += " " + ct.Name + " visible=" + ex(ct.Visible) + " style=" + ex(ct.Style) + " width=" + ct.Width + " align=" + ct.Align + " margin=" + ct.MarginLeft + "/" + ct.MarginTop + evs(ct.Events) + " ext=" + xp(ct.ExtendedProperties); }
   else if (lk != null) { line += " " + lk.Name + " visible=" + ex(lk.Visible) + " enabled=" + ex(lk.Enabled) + " style=" + ex(lk.Style) + " onclick=" + dest(lk.OnClick.Destination) + " args=" + ar(lk.OnClick.Arguments) + " ext=" + xp(lk.ExtendedProperties); }
   else if (bt != null) { line += " " + bt.Name + " visible=" + ex(bt.Visible) + " enabled=" + ex(bt.Enabled) + " style=" + ex(bt.Style) + " onclick=" + dest(bt.OnClick.Destination) + " args=" + ar(bt.OnClick.Arguments) + " ext=" + xp(bt.ExtendedProperties); }
   else if (ls != null) { line += " " + ls.Name + " source=" + ex(ls.Source) + " style=" + ex(ls.Style) + " ext=" + xp(ls.ExtendedProperties); }
   else if (tb != null) { line += " " + tb.Name + " source=" + ex(tb.Source) + " style=" + ex(tb.Style) + " rowstyle=" + ex(tb.StyleRow) + " ext=" + xp(tb.ExtendedProperties); }
   else if (hc != null) { line += " sort=" + ex(hc.SortAttribute); }
   else if (inp != null) { line += " " + inp.Name + " var=" + ex(inp.Variable) + " prompt=" + ex(inp.Prompt) + " style=" + ex(inp.Style) + " onchange=" + dest(inp.OnChange.Destination) + " ext=" + xp(inp.ExtendedProperties); }
   else if (dd != null) { line += " " + dd.Name + " var=" + ex(dd.Variable) + " list=" + ex(dd.List) + " values=" + ex(dd.Values) + " labels=" + ex(dd.Labels) + " style=" + ex(dd.Style) + " onchange=" + dest(dd.OnChange.Destination); }
   else if (rg != null) { line += " " + rg.Name + " var=" + ex(rg.Variable) + " style=" + ex(rg.Style) + " onchange=" + dest(rg.OnChange.Destination); }
   else if (rb != null) { line += " value=" + ex(rb.Value); }
   else if (im != null) { line += " " + im.Name + " type=" + im.Type + " image=" + (im.Image == null ? "" : im.Image.Name) + evs(im.Events) + " url=" + ex(im.Url); }
   else if (ic != null) { line += " icon=" + ic.Icon + " size=" + ic.IconSize + " style=" + ex(ic.Style) + evs(ic.Events); }
   else if (cb != null) { line += " var=" + ex(cb.Variable); }
   else if (sc != null) { line += " var=" + ex(sc.Variable); }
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
   var ec = n as OutSystems.Model.Logic.Nodes.IExecuteClientActionNode;
   var re = n as OutSystems.Model.Logic.Nodes.IRaiseExceptionNode;
   var js = n as OutSystems.Model.Logic.Nodes.IJavaScriptNode;
   var cm = n as OutSystems.Model.Logic.Nodes.ICommentNode;
   var eh = n as OutSystems.Model.Logic.Nodes.IExceptionHandlerNode;
   var st = n as OutSystems.Model.Logic.Nodes.IStartNode;
   var dn = n as OutSystems.Model.Logic.Nodes.IDestinationNode;
   var rf = n as OutSystems.Model.Logic.Nodes.IRefreshDataNode;
   var aj = n as OutSystems.Model.Logic.Nodes.IAjaxRefreshNode;
   var tr = n as OutSystems.Model.Logic.Nodes.ITriggerNode;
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
   else if (sq != null) { line += "SQL " + sq.Name + " args=" + ar(sq.Arguments) + " ->" + tg(sq.Target); }
   else if (es != null) { line += "CALL_SERVER " + es.Name + " action=" + (es.Action == null ? "null" : es.Action.Name) + " args=" + ar(es.Arguments) + " ->" + tg(es.Target); }
   else if (ec != null) { line += "CALL_CLIENT " + ec.Name + " action=" + (ec.Action == null ? "null" : ec.Action.Name) + " args=" + ar(ec.Arguments) + " ->" + tg(ec.Target); }
   else if (rf != null) { line += "REFRESH_DATA " + dest(rf.DataSource) + " args=" + ar(rf.Arguments) + " ->" + tg(rf.Target); }
   else if (tr != null) { line += "TRIGGER " + (tr.Event == null ? "-" : tr.Event.ToString().Split('(')[0].Trim()) + " ->" + tg(tr.Target); }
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
