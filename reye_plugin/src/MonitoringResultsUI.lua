local MonitoringResultsUI = {}
local ReportText = require(script.Parent.ReportText)
local Dropdown = require(script.Parent.Dropdown)
local colors = {
    background = Color3.fromRGB(26, 27, 29),
    card = Color3.fromRGB(36, 38, 41),
    selected = Color3.fromRGB(57, 60, 64),
    text = Color3.fromRGB(212, 233, 232),
    accent = Color3.fromRGB(151, 172, 223),
    included = Color3.fromRGB(95, 205, 130),
    excluded = Color3.fromRGB(255, 110, 110),
}

-- Each column scrolls independently, including long reports and code excerpts.
local function column(parent, position, size)
    local frame = Instance.new("ScrollingFrame")
    frame.Position = position
    frame.Size = size
    frame.BackgroundColor3 = colors.background
    frame.BorderSizePixel = 0
    frame.ScrollBarThickness = 6
    frame.ScrollBarImageColor3 = colors.accent
    frame.CanvasSize = UDim2.fromOffset(0, 0)
    frame.AutomaticCanvasSize = Enum.AutomaticSize.Y
    frame.Parent = parent

    local padding = Instance.new("UIPadding")
    padding.PaddingTop = UDim.new(0, 16)
    padding.PaddingBottom = UDim.new(0, 16)
    padding.PaddingLeft = UDim.new(0, 12)
    padding.PaddingRight = UDim.new(0, 12)
    padding.Parent = frame

    local layout = Instance.new("UIListLayout")
    layout.SortOrder = Enum.SortOrder.LayoutOrder
    layout.Padding = UDim.new(0, 12)
    layout.Parent = frame
    return frame
end

local function clear(frame)
    for _, child in ipairs(frame:GetChildren()) do
        if child:IsA("GuiObject") then
            child:Destroy()
        end
    end
    frame.CanvasPosition = Vector2.zero
end

local function text(parent, value, color)
    local item = Instance.new("TextLabel")
    item.Size = UDim2.new(1, 0, 0, 0)
    item.AutomaticSize = Enum.AutomaticSize.Y
    item.BackgroundTransparency = 1
    item.RichText = true
    item.Text = ReportText.highlight(value)
    item.TextColor3 = color or colors.text
    item.TextSize = 16
    item.Font = Enum.Font.Gotham
    item.TextWrapped = true
    item.TextXAlignment = Enum.TextXAlignment.Left
    item.TextYAlignment = Enum.TextYAlignment.Top
    item.LayoutOrder = #parent:GetChildren()
    item.Parent = parent
    return item
end

local function textBlock(item)
    item.BackgroundTransparency = 0
    item.BackgroundColor3 = colors.card
    item.BorderSizePixel = 0
    local inset = Instance.new("UIPadding")
    inset.PaddingTop = UDim.new(0, 10)
    inset.PaddingBottom = UDim.new(0, 10)
    inset.PaddingLeft = UDim.new(0, 12)
    inset.PaddingRight = UDim.new(0, 12)
    inset.Parent = item
    local corner = Instance.new("UICorner")
    corner.CornerRadius = UDim.new(0, 6)
    corner.Parent = item
end

function MonitoringResultsUI.create(plugin, generateCode)
    local settings = DockWidgetPluginGuiInfo.new(Enum.InitialDockState.Float, false, true, 850, 600, 600, 360)
    local panel = plugin:CreateDockWidgetPluginGuiAsync("ReyeMonitoringResults", settings)
    panel.Title = "Reye Monitoring Plan"
    local list = column(panel, UDim2.fromScale(0, 0), UDim2.new(0.35, 0, 1, 0))
    local details = column(panel, UDim2.fromScale(0.35, 0), UDim2.new(0.65, 0, 1, 0))
    local selected
    local generating = false

    local function heading(parent, value)
        local item = text(parent, value, colors.accent)
        item.Font = Enum.Font.GothamBold
    end

    local function button(parent, title, callback)
        local item = Instance.new("TextButton")
        item.Size = UDim2.new(1, 0, 0, 0)
        item.AutomaticSize = Enum.AutomaticSize.Y
        item.Text = title
        item.TextSize = 16
        item.Font = Enum.Font.GothamBold
        item.TextColor3 = colors.accent
        item.TextWrapped = true
        item.TextXAlignment = Enum.TextXAlignment.Left
        item.LayoutOrder = #parent:GetChildren()
        item.Parent = parent
        textBlock(item)
        item.Activated:Connect(callback)
        return item
    end

    local function section(title, value)
        local content
        local header
        header = button(details, "+   " .. title, function()
            Dropdown.toggle(header, content, title)
        end)
        content = Instance.new("Frame")
        content.Size = UDim2.new(1, 0, 0, 0)
        content.AutomaticSize = Enum.AutomaticSize.Y
        content.BackgroundTransparency = 1
        content.Visible = false
        content.LayoutOrder = #details:GetChildren()
        content.Parent = details
        local layout = Instance.new("UIListLayout")
        layout.Parent = content
        textBlock(text(content, value))
    end

    local function prompt()
        clear(details)
        heading(details, "MONITORING PLAN")
        text(details, "Select a value to see why it matters and where to collect it.")
    end

    local results = {}
    function results.show(report, scripts)
        clear(list)
        clear(details)
        selected = nil
        heading(list, "DEFAULT VALUES")
        local values = {
            {name = "Position", reason = "Compare movement over time with timestamps. Account for teleports, respawns, vehicles, and game rules.", source = "Player character's HumanoidRootPart.Position", scripts = {}},
            {name = "Rotation", reason = "Record orientation alongside movement. Interpret changes using the game's controls and camera behavior.", source = "Player character's HumanoidRootPart.CFrame orientation", scripts = {}},
            {name = "Health", reason = "Compare health changes with damage, healing, and respawn events.", source = "Player character's Humanoid.Health", scripts = {}},
        }
        local selectedValues = {}
        for index in ipairs(report.values) do selectedValues[index] = true end
        local function addValue(value, isDefault, index)
            local item
            item = button(list, value.name, function()
                local previous = selected
                if previous then previous.BackgroundColor3 = colors.card end
                if previous == item then
                    selected = nil
                    prompt()
                    return
                end
                selected = item
                item.BackgroundColor3 = colors.selected
                clear(details)
                heading(details, string.upper(value.name))
                section("WHY TRACK IT", value.reason)
                if not isDefault then
                    section("DATA SOURCE", value.source)
                    section("RELATED SCRIPTS", table.concat(value.scripts, "\n"))
                    local toggle
                    toggle = button(details, selectedValues[index] and "Included - click to exclude" or "Excluded - click to include", function()
                        selectedValues[index] = not selectedValues[index]
                        toggle.TextColor3 = selectedValues[index] and colors.included or colors.excluded
                        toggle.Text = selectedValues[index] and "Included - click to exclude" or "Excluded - click to include"
                        item.Text = (selectedValues[index] and "" or "[Excluded] ") .. value.name
                    end)
                    toggle.TextColor3 = selectedValues[index] and colors.included or colors.excluded
                end
            end)
        end
        for _, value in ipairs(values) do addValue(value, true) end
        heading(list, "AI SUGGESTIONS (" .. #report.values .. ")")
        for index, value in ipairs(report.values) do addValue(value, false, index) end
        if #report.values == 0 then text(list, "No additional values identified.") end
        heading(list, "MOVEMENT LIMITS")
        text(list, "Starting values only: adjust for your game. Limits must be exceeded continuously. Speeds are averaged between samples; fast full spins can be missed.")
        local function numberInput(title, default)
            text(list, title)
            local input = Instance.new("TextBox")
            input.Size = UDim2.new(1, 0, 0, 44)
            input.BackgroundColor3 = colors.card
            input.BorderSizePixel = 0
            input.TextColor3 = colors.text
            input.Font = Enum.Font.Gotham
            input.TextSize = 16
            input.Text = tostring(default)
            input.ClearTextOnFocus = false
            input.LayoutOrder = #list:GetChildren()
            input.Parent = list
            local corner = Instance.new("UICorner")
            corner.CornerRadius = UDim.new(0, 6)
            corner.Parent = input
            return input
        end
        local speedInput = numberInput("Maximum speed (studs/second)", 30)
        local rotationInput = numberInput("Maximum rotation speed (degrees/second)", 45)
        local durationInput = numberInput("Violation duration (seconds, up to 120)", 4)
        local feedback = text(list, "")
        feedback.Visible = false
        local insertButton
        insertButton = button(list, "Insert Monitoring Scripts", function()
            if generating then return end
            local limits = {max_speed = tonumber(speedInput.Text), max_rotation_speed = tonumber(rotationInput.Text), duration = tonumber(durationInput.Text)}
            local function positive(value)
                return value and value > 0 and value < math.huge
            end
            if not positive(limits.max_speed) or not positive(limits.max_rotation_speed)
                or not positive(limits.duration) or limits.duration > 120 then
                feedback.Text = "Enter positive numbers for all limits. Duration must be at most 120 seconds."
                feedback.Visible = true
                return
            end
            generating = true
            insertButton.Active = false
            insertButton.AutoButtonColor = false
            insertButton.Text = "Generating script..."
            local plan = {values = {}, limits = limits}
            for index, value in ipairs(report.values) do
                if selectedValues[index] then table.insert(plan.values, value) end
            end
            feedback.Text = "Generating a script preview. Progress and cancellation are available in the main Reye panel."
            feedback.Visible = true
            local ok, message = pcall(generateCode, plan, scripts)
            generating = false
            insertButton.Active = true
            insertButton.AutoButtonColor = true
            insertButton.Text = "Insert Monitoring Scripts"
            feedback.Text = ok and "See the main Reye panel for the generation result." or tostring(message)
        end)
        prompt()
        panel.Enabled = true
    end
    function results.open()
        panel.Enabled = true
    end
    return results
end

return MonitoringResultsUI
