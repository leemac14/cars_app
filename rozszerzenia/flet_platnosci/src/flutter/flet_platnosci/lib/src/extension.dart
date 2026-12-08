import 'package:flet/flet.dart';

import 'platnosci.dart';

class Extension extends FletExtension {
  @override
  FletService? createService(Control control) {
    switch (control.type) {
      case "PlatnosciPlay":
        return PlatnosciPlayService(control: control);
      default:
        return null;
    }
  }
}
