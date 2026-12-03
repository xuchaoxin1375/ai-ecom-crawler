import { ImageProxySettings } from "./ImageProxySettings";
import { PreviewDisplaySettings } from "./PreviewDisplaySettings";
import { SettingsPageHeader } from "./SettingsPageHeader";
import { useSettingsOutlet } from "./settingsContext";

export function DisplaySettingsPage() {
  const { readOnly } = useSettingsOutlet();

  return (
    <>
      <SettingsPageHeader
        title="图片与预览"
        description="图片代理决定商品图和原网页源码的加载出口；列表与预览设置保存在服务端，同一服务的所有浏览器共享。"
      />
      <ImageProxySettings />
      <PreviewDisplaySettings readOnly={readOnly} />
    </>
  );
}
