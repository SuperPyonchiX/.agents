using NextDesign.Core;
using NextDesign.Desktop;
using System;

const string LogCategory = "SpecCheck";

public void Run(ICommandContext context, ICommandParams parameters)
{
    try
    {
        var project = App.Workspace.CurrentProject;
        if (project == null)
        {
            App.Window.UI.ShowInformationDialog("プロジェクトを開いてください", "仕様チェック");
            return;
        }
        var path = Path.Combine(Path.GetTempPath(), "spec-check.txt");
        File.WriteAllText(path, project.Name);
        Output.WriteLine(LogCategory, "書き出しました: " + path);
    }
    catch (Exception e)
    {
        Output.WriteLine(LogCategory, "エラー: " + e.Message);
    }
}

public void ProjectOnBeforeSave(IEventContext context, IEventParams eventParams)
{
    Output.WriteLine(LogCategory, "保存前の検査");
}

public void FunctionOnFieldChanged(ICommandContext context, ICommandParams parameters)
{
    Output.WriteLine(LogCategory, "機能のフィールドが変わりました");
}
