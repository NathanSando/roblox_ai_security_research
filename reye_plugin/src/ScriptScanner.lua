local ScriptScanner = {}

function ScriptScanner.Scan()

    -- Create the table to store scripts.
    local scripts = {}

    local reye = game:GetService("ServerStorage"):FindFirstChild("Reye")

    local monitoring = game:GetService("ServerScriptService"):FindFirstChild("ReyeMonitoring")
    local monitoringData = game:GetService("ServerStorage"):FindFirstChild("ReyeMonitoringData")
    local function isHelper(object)
        local current = object
        while current and current ~= game do
            if current == reye or current == monitoring or current == monitoringData
                or current:GetAttribute("ReyeGenerated") == true then
                return true
            end
            current = current.Parent
        end
        return false
    end

    -- Find scripts that exist in the workspace.
    for _, object in ipairs(game:GetDescendants()) do

        -- Check if the object is a script and make sure it doesn't include the plugin code.
        if object:IsA("LuaSourceContainer") and not isHelper(object) then
            -- If it is a script then add it to the table.
            table.insert(scripts, {
                -- Get the object's name.
                name = object.Name,
                -- Get the object's path.
                path = object:GetFullName(),
                -- Get the object's class.
                class = object.ClassName,
                -- Get all code.
                source = object.Source
            })
        end

    end

    -- Return all scripts collected.
    return scripts

end

return ScriptScanner