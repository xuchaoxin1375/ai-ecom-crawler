import { ManualCollectorSettingsCard } from "../manual/ManualCollectorSettingsCard";
import { CollectionPolicySettings } from "./CollectionPolicySettings";
import { SettingsPageHeader } from "./SettingsPageHeader";
import { useSettingsOutlet } from "./settingsContext";

export function CollectionSettingsPage() {
  const { readOnly } = useSettingsOutlet();
  return (
    <>
      <SettingsPageHeader
        title="采集计划"
        description="这里保存服务层默认值和没有站点级覆盖时的速率；只影响之后创建的任务，不需要重启。"
      />
      <CollectionPolicySettings />
      <ManualCollectorSettingsCard readOnly={readOnly} />
    </>
  );
}
