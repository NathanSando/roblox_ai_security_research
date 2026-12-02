local MonitoringInstaller = {}
local RunService = game:GetService("RunService")
local History = game:GetService("ChangeHistoryService")
local ScriptScanner = require(script.Parent.ScriptScanner)

local function sameScripts(expected)
    local current = ScriptScanner.Scan()
    local function sorted(scripts)
        local entries = {}
        for _, item in ipairs(scripts) do
            table.insert(entries, item.path .. "\0" .. item.class .. "\0" .. item.source)
        end
        table.sort(entries)
        return entries
    end
    local before, after = sorted(expected), sorted(current)
    if #before ~= #after then return false end
    for index, entry in ipairs(before) do
        if entry ~= after[index] then return false end
    end
    return true
end

function MonitoringInstaller.create(plugin)
    local settings = DockWidgetPluginGuiInfo.new(Enum.InitialDockState.Float, false, true, 850, 650, 600, 400)
    local panel = plugin:CreateDockWidgetPluginGuiAsync("ReyeMonitoringPreview", settings)
    panel.Title = "Reye - Preview Monitoring Script"
    local frame = Instance.new("ScrollingFrame")
    frame.Size = UDim2.fromScale(1, 1)
    frame.BackgroundColor3 = Color3.fromRGB(26, 27, 29)
    frame.BorderSizePixel = 0
    frame.CanvasSize = UDim2.new()
    frame.AutomaticCanvasSize = Enum.AutomaticSize.Y
    frame.ScrollBarThickness = 6
    frame.Parent = panel
    local padding = Instance.new("UIPadding")
    padding.PaddingTop = UDim.new(0, 16)
    padding.PaddingBottom = UDim.new(0, 16)
    padding.PaddingLeft = UDim.new(0, 16)
    padding.PaddingRight = UDim.new(0, 16)
    padding.Parent = frame
    local layout = Instance.new("UIListLayout")
    layout.SortOrder = Enum.SortOrder.LayoutOrder
    layout.Padding = UDim.new(0, 12)
    layout.Parent = frame
    local function label(value, order)
        local item = Instance.new("TextLabel")
        item.Size = UDim2.new(1, 0, 0, 0)
        item.AutomaticSize = Enum.AutomaticSize.Y
        item.BackgroundTransparency = 1
        item.Font = Enum.Font.Gotham
        item.TextSize = 16
        item.TextColor3 = Color3.fromRGB(212, 233, 232)
        item.TextWrapped = true
        item.TextXAlignment = Enum.TextXAlignment.Left
        item.Text = value
        item.LayoutOrder = order
        item.Parent = frame
        return item
    end
    local title = label("PREVIEW AND APPROVE", 1)
    title.Font = Enum.Font.GothamBold
    title.TextColor3 = Color3.fromRGB(151, 172, 223)
    label("Add ServerScriptService.ReyeMonitoring.Collector. Runs only in Studio playtests. Samples every 2 seconds and uploads player IDs, names, and monitored values to your local Python backend every 10 seconds. The database retains up to 300 samples per player per session, plus AI assessments. Reviews run at most once every 30 seconds per player when the AI is available. Each collector startup clears all saved players, samples, and AI assessments from the database. Stopping Play ends collection; the next run starts fresh. Enable Allow HTTP Requests in Game Settings before playing. Existing game scripts are not edited.", 2)
    local renameWarning = label("Do not rename the ReyeMonitoring or ReyeMonitoringData folders. Reye uses these names to exclude its helper code from scans.", 3)
    renameWarning.TextColor3 = Color3.fromRGB(255, 110, 110)
    renameWarning.Font = Enum.Font.GothamBold
    renameWarning.BackgroundTransparency = 0
    renameWarning.BackgroundColor3 = Color3.fromRGB(48, 32, 34)
    renameWarning.BorderSizePixel = 0
    local warningPadding = Instance.new("UIPadding")
    warningPadding.PaddingTop = UDim.new(0, 12)
    warningPadding.PaddingBottom = UDim.new(0, 12)
    warningPadding.PaddingLeft = UDim.new(0, 14)
    warningPadding.PaddingRight = UDim.new(0, 14)
    warningPadding.Parent = renameWarning
    local warningCorner = Instance.new("UICorner")
    warningCorner.CornerRadius = UDim.new(0, 8)
    warningCorner.Parent = renameWarning
    local summary = label("", 4)
    local code = Instance.new("TextBox")
    code.Size = UDim2.new(1, 0, 0, 0)
    code.AutomaticSize = Enum.AutomaticSize.Y
    code.BackgroundColor3 = Color3.fromRGB(36, 38, 41)
    code.BorderSizePixel = 0
    code.Font = Enum.Font.Code
    code.TextSize = 14
    code.TextColor3 = Color3.fromRGB(212, 233, 232)
    code.TextWrapped = true
    code.TextXAlignment = Enum.TextXAlignment.Left
    code.TextYAlignment = Enum.TextYAlignment.Top
    code.MultiLine = true
    code.ClearTextOnFocus = false
    code.TextEditable = false
    code.LayoutOrder = 5
    code.Parent = frame
    local existsWarning = renameWarning:Clone()
    existsWarning.Text = "ReyeMonitoring already exists in ServerScriptService. Delete the old folder, then click Approve and Insert Script again. Do not rename the folder."
    existsWarning.LayoutOrder = 6
    existsWarning.Visible = false
    existsWarning.Parent = frame
    local feedback = label("", 7)
    local approve = Instance.new("TextButton")
    approve.Size = UDim2.new(1, 0, 0, 44)
    approve.BackgroundColor3 = Color3.fromRGB(36, 38, 41)
    approve.BorderSizePixel = 0
    approve.Text = "Approve and Insert Script"
    approve.Font = Enum.Font.GothamBold
    approve.TextSize = 16
    approve.TextColor3 = Color3.fromRGB(95, 205, 130)
    approve.LayoutOrder = 8
    approve.Parent = frame
    local corner = Instance.new("UICorner")
    corner.CornerRadius = UDim.new(0, 8)
    corner.Parent = approve
    local dismiss = approve:Clone()
    dismiss.Text = "Close Preview"
    dismiss.LayoutOrder = 9
    dismiss.Parent = frame
    dismiss.Activated:Connect(function() panel.Enabled = false end)
    local pending
    local installing = false
    approve.Activated:Connect(function()
        if not pending or installing then return end
        installing = true
        existsWarning.Visible = false
        local ok, message = pcall(function()
            if RunService:IsRunning() then error("Stop the playtest before installing.") end
            if not sameScripts(pending.scripts) then error("Game scripts changed. Scan again before installing this plan.") end
            local parent = game:GetService("ServerScriptService")
            if parent:FindFirstChild("ReyeMonitoring") then
                existsWarning.Visible = true
                feedback.Text = ""
                return
            end
            local recording = History:TryBeginRecording("ReyeMonitoringInstall", "Insert Reye monitoring script")
            if not recording then error("Studio could not start an undo recording. Try again in edit mode.") end
            local created
            local helperFolder
            local added, reason = pcall(function()
                helperFolder = Instance.new("Folder")
                helperFolder.Name = "ReyeMonitoring"
                helperFolder:SetAttribute("ReyeGenerated", true)
                helperFolder.Parent = parent
                created = Instance.new("Script")
                created.Name = "Collector"
                created.Source = pending.source
                created:SetAttribute("ReyeGenerated", true)
                created:SetAttribute("ReyeGenerationId", pending.generationId)
                created.Parent = helperFolder
                History:FinishRecording(recording, Enum.FinishRecordingOperation.Commit)
            end)
            if not added then
                if created then created:Destroy() end
                if helperFolder then helperFolder:Destroy() end
                History:FinishRecording(recording, Enum.FinishRecordingOperation.Cancel)
                error(reason)
            end
            game:GetService("Selection"):Set({created})
            pending = nil
            approve.Visible = false
            feedback.Text = "Installed. Run the Python backend and start a Studio playtest with HTTP requests enabled. View saved players at http://127.0.0.1:5000/users and history at /monitoring/players/USER_ID. Do not rename the ReyeMonitoring or ReyeMonitoringData folders. Studio Undo removes the inserted helper folder."
        end)
        if not ok then feedback.Text = tostring(message) end
        installing = false
    end)
    local preview = {}
    function preview.show(generated, scripts)
        pending = {source = generated.source, scripts = scripts, generationId = generated.generation_id}
        local lines = {"DEFAULTS: Position, rotation, health."}
        if generated.limits then
            table.insert(lines, string.format("LIMITS: %g studs/second; %g degrees/second; %g seconds sustained. Exceeding these limits marks the player suspicious for review.", generated.limits.max_speed, generated.limits.max_rotation_speed, generated.limits.duration))
        end
        for _, value in ipairs(generated.included) do
            table.insert(lines, "\nINCLUDED: " .. value.name .. " ? " .. value.note)
        end
        for _, value in ipairs(generated.manual) do
            table.insert(lines, "\nMANUAL INTEGRATION: " .. value.name .. " ? " .. value.note)
        end
        summary.Text = table.concat(lines, "\n")
        code.Text = generated.source
        feedback.Text = "Review the code and any manual-integration notes before approving."
        existsWarning.Visible = false
        approve.Visible = true
        frame.CanvasPosition = Vector2.zero
        panel.Enabled = true
    end
    return preview
end

return MonitoringInstaller
